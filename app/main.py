import io
from typing import Optional
import pdfplumber
from pydantic import BaseModel
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from . import db
from .llm import extract_property

app = FastAPI(title="Property Brochure Extractor")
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
    cashback_aud: Optional[int] = None


@app.on_event("startup")
def startup():
    db.init_db()


def pdf_to_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages).strip()


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted")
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
    if changes.get("cashback_aud", 0) < 0:
        raise HTTPException(422, "cashback_aud cannot be negative")
    if not db.resolve_review(prop_id, True, changes):
        raise HTTPException(404, "No pending item with that id")
    return {"status": "approved"}


@app.post("/api/review/{prop_id}/reject")
def reject(prop_id: int):
    if not db.resolve_review(prop_id, False):
        raise HTTPException(404, "No pending item with that id")
    return {"status": "rejected"}


@app.get("/api/stats")
def stats():
    return db.stats()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
