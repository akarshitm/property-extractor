import io
import os
import secrets
from typing import Optional
import pdfplumber
from pydantic import BaseModel
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import Response, PlainTextResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from . import db
from .seed import seed_if_empty
from .llm import extract_property

app = FastAPI(title="Property Brochure Extractor")

# Optional protection for public deployments. If APP_PASSWORD is set, every route
# except /healthz needs HTTP Basic auth (browser shows a login box; any username works).
APP_PASSWORD = os.getenv("APP_PASSWORD")
MAX_UPLOADS_PER_DAY = int(os.getenv("MAX_UPLOADS_PER_DAY", "50"))   # caps LLM spend


@app.middleware("http")
async def require_password(request: Request, call_next):
    if APP_PASSWORD and request.url.path != "/healthz":
        import base64
        header = request.headers.get("authorization", "")
        ok = False
        if header.lower().startswith("basic "):
            try:
                _, _, given = base64.b64decode(header[6:]).decode().partition(":")
                ok = secrets.compare_digest(given.encode(), APP_PASSWORD.encode())
            except Exception:
                ok = False
        if not ok:
            return Response("Authentication required", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Property Extractor"'})
    return await call_next(request)


@app.get("/healthz")
def healthz():
    return PlainTextResponse("ok")
STATIC = Path(__file__).parent / "static"
MAX_BYTES = 10 * 1024 * 1024
LOW_CONFIDENCE = 0.8
OPTIONAL_FIELDS = ("developer", "bedrooms", "bathrooms", "completion_date")


def review_reason(prop) -> Optional[str]:
    """Return why a human must check this extraction, or None if it can be auto-approved."""
    reasons = []
    if prop.confidence < LOW_CONFIDENCE:
        reasons.append(f"low confidence ({prop.confidence:.2f})")
    missing = [f for f in OPTIONAL_FIELDS if getattr(prop, f) is None]
    if len(missing) >= 2:
        reasons.append("missing " + ", ".join(missing))
    return "; ".join(reasons) or None


class ReviewEdit(BaseModel):
    address: Optional[str] = None
    suburb: Optional[str] = None
    developer: Optional[str] = None
    price_aud: Optional[int] = None
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    completion_date: Optional[str] = None


@app.on_event("startup")
def startup():
    db.init_db()
    seed_if_empty()


def pdf_to_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages).strip()


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted")
    if db.uploads_today() >= MAX_UPLOADS_PER_DAY:
        raise HTTPException(429, "Daily upload limit reached. Try again tomorrow.")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File too large (10 MB max)")
    try:
        text = pdf_to_text(data)
    except Exception as e:
        db.add_document(file.filename, "failed", f"Could not read PDF: {e}")
        raise HTTPException(422, "Could not read this PDF")
    if len(text) < 30:
        db.add_document(file.filename, "failed", "No text found (scanned PDF? OCR not supported yet)")
        raise HTTPException(422, "No text found in PDF (scanned documents are not supported yet)")
    try:
        prop = extract_property(text)
    except Exception as e:
        db.add_document(file.filename, "failed", str(e)[:500])
        raise HTTPException(502, f"Extraction failed: {str(e)[:200]}")
    reason = review_reason(prop)
    status = "needs_review" if reason else "processed"
    doc_id = db.add_document(file.filename, status)
    db.upsert_property(prop.model_dump(), doc_id,
                       review_status="pending" if reason else "approved", review_reason=reason)
    return {"status": status, "review_reason": reason, "property": prop.model_dump()}


@app.get("/api/properties")
def properties():
    return db.list_properties()


@app.delete("/api/properties/{prop_id}")
def remove_property(prop_id: int):
    if not db.delete_property(prop_id):
        raise HTTPException(404, "No property with that id")
    return {"status": "deleted"}


@app.delete("/api/properties")
def remove_all():
    return {"status": "cleared", "removed": db.clear_all()}


@app.get("/api/review")
def review_queue():
    return db.list_pending()


@app.post("/api/review/{prop_id}/approve")
def approve(prop_id: int, edits: ReviewEdit = ReviewEdit()):
    changes = edits.model_dump(exclude_none=True)
    if "price_aud" in changes and changes["price_aud"] <= 0:
        raise HTTPException(422, "price_aud must be greater than 0")
    for f in ("bedrooms", "bathrooms"):
        if f in changes and not 0 <= changes[f] <= 10:
            raise HTTPException(422, f"{f} must be between 0 and 10")
    if not db.resolve_review(prop_id, True, changes):
        raise HTTPException(404, "No pending item with that id")
    return {"status": "approved"}


@app.post("/api/review/{prop_id}/reject")
def reject(prop_id: int):
    if not db.resolve_review(prop_id, False):
        raise HTTPException(404, "No pending item with that id")
    return {"status": "rejected"}


class RuleIn(BaseModel):
    developer: str
    commission_pct: float
    buyer_share_pct: float


@app.get("/api/rules")
def get_rules():
    return db.list_rules()


@app.put("/api/rules")
def put_rule(rule: RuleIn):
    name = rule.developer.strip()
    if not name or len(name) > 100:
        raise HTTPException(422, "developer name is required (max 100 characters)")
    if not 0 <= rule.commission_pct <= 20:
        raise HTTPException(422, "commission_pct must be between 0 and 20")
    if not 0 <= rule.buyer_share_pct <= 100:
        raise HTTPException(422, "buyer_share_pct must be between 0 and 100")
    db.upsert_rule(name, rule.commission_pct, rule.buyer_share_pct)
    return {"status": "saved"}


@app.delete("/api/rules/{rule_id}")
def remove_rule(rule_id: int):
    if not db.delete_rule(rule_id):
        raise HTTPException(404, "No such rule (the default rule cannot be deleted)")
    return {"status": "deleted"}


@app.get("/api/stats")
def stats():
    return db.stats()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
