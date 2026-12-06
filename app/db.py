import os
import sqlite3
from pathlib import Path

# DB_PATH env var lets a container put the database on a writable path (e.g. /tmp/app.db)
DB_PATH = Path(os.getenv("DB_PATH") or Path(__file__).resolve().parent.parent / "data" / "app.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  filename TEXT NOT NULL,
  status TEXT NOT NULL,              -- processed | failed | needs_review
  error TEXT,
  uploaded_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS properties (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  address TEXT NOT NULL UNIQUE,
  suburb TEXT NOT NULL,
  developer TEXT,
  price_aud INTEGER NOT NULL,
  bedrooms INTEGER,
  bathrooms INTEGER,
  completion_date TEXT,
  cashback_aud INTEGER,
  confidence REAL,
  source_quote TEXT,
  document_id INTEGER REFERENCES documents(id),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_properties_suburb ON properties(suburb);
"""

# Columns added after the first version; applied to existing databases too.
MIGRATIONS = {
    "review_status": "TEXT NOT NULL DEFAULT 'approved'",   # approved | pending | rejected
    "review_reason": "TEXT",
    "reviewed_at": "TEXT",
}

EDITABLE = {"address", "suburb", "developer", "price_aud", "bedrooms", "bathrooms",
            "completion_date", "cashback_aud"}


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as c:
        c.executescript(SCHEMA)
        existing = {r["name"] for r in c.execute("PRAGMA table_info(properties)")}
        for col, ddl in MIGRATIONS.items():
            if col not in existing:
                c.execute(f"ALTER TABLE properties ADD COLUMN {col} {ddl}")
        c.execute("CREATE INDEX IF NOT EXISTS idx_properties_review ON properties(review_status)")


def uploads_today() -> int:
    with get_conn() as c:
        return c.execute("SELECT COUNT(*) FROM documents WHERE date(uploaded_at)=date('now')").fetchone()[0]


def add_document(filename, status, error=None) -> int:
    with get_conn() as c:
        cur = c.execute("INSERT INTO documents(filename,status,error) VALUES (?,?,?)", (filename, status, error))
        return cur.lastrowid


def upsert_property(p: dict, document_id: int, review_status: str = "approved", review_reason: str | None = None):
    """Insert or update by address, so re-uploading the same brochure is safe."""
    with get_conn() as c:
        c.execute(
            """INSERT INTO properties(address,suburb,developer,price_aud,bedrooms,bathrooms,
                   completion_date,cashback_aud,confidence,source_quote,document_id,review_status,review_reason)
               VALUES (:address,:suburb,:developer,:price_aud,:bedrooms,:bathrooms,
                   :completion_date,:cashback_aud,:confidence,:source_quote,:document_id,:review_status,:review_reason)
               ON CONFLICT(address) DO UPDATE SET
                   suburb=excluded.suburb, developer=excluded.developer, price_aud=excluded.price_aud,
                   bedrooms=excluded.bedrooms, bathrooms=excluded.bathrooms,
                   completion_date=excluded.completion_date, cashback_aud=excluded.cashback_aud,
                   confidence=excluded.confidence, source_quote=excluded.source_quote,
                   document_id=excluded.document_id, review_status=excluded.review_status,
                   review_reason=excluded.review_reason, reviewed_at=NULL, updated_at=datetime('now')""",
            {**p, "document_id": document_id, "review_status": review_status, "review_reason": review_reason},
        )


def list_pending():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM properties WHERE review_status='pending' ORDER BY updated_at DESC")]


def resolve_review(prop_id: int, approve: bool, edits: dict | None = None) -> bool:
    """Approve (optionally with human edits) or reject a pending property."""
    edits = {k: v for k, v in (edits or {}).items() if k in EDITABLE}
    sets = [f"{k}=:{k}" for k in edits]
    sets += ["review_status=:status", "reviewed_at=datetime('now')", "updated_at=datetime('now')"]
    with get_conn() as c:
        cur = c.execute(
            f"UPDATE properties SET {', '.join(sets)} WHERE id=:id AND review_status='pending'",
            {**edits, "status": "approved" if approve else "rejected", "id": prop_id})
        return cur.rowcount == 1


def stats() -> dict:
    """Dashboard numbers only count human-approved or auto-approved properties."""
    with get_conn() as c:
        kpi = dict(c.execute(
            """SELECT COUNT(*) AS properties, COALESCE(ROUND(AVG(price_aud)),0) AS avg_price,
                      COALESCE(ROUND(AVG(cashback_aud)),0) AS avg_cashback
               FROM properties WHERE review_status='approved'""").fetchone())
        kpi["documents"] = c.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        kpi["failed"] = c.execute("SELECT COUNT(*) FROM documents WHERE status='failed'").fetchone()[0]
        kpi["pending_review"] = c.execute("SELECT COUNT(*) FROM properties WHERE review_status='pending'").fetchone()[0]
        by_suburb = [dict(r) for r in c.execute(
            """SELECT suburb, ROUND(AVG(price_aud)) AS avg_price, COUNT(*) AS n FROM properties
               WHERE review_status='approved' GROUP BY suburb ORDER BY avg_price DESC""")]
        per_day = [dict(r) for r in c.execute(
            "SELECT date(uploaded_at) AS day, COUNT(*) AS uploads FROM documents GROUP BY day ORDER BY day")]
        return {"kpi": kpi, "by_suburb": by_suburb, "per_day": per_day}


def list_properties():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM properties WHERE review_status='approved' ORDER BY updated_at DESC")]


def delete_property(prop_id: int) -> bool:
    """Remove a property and the document record it came from."""
    with get_conn() as c:
        row = c.execute("SELECT document_id FROM properties WHERE id=?", (prop_id,)).fetchone()
        if not row:
            return False
        c.execute("DELETE FROM properties WHERE id=?", (prop_id,))
        if row["document_id"] is not None:
            c.execute("DELETE FROM documents WHERE id=? AND id NOT IN (SELECT document_id FROM properties WHERE document_id IS NOT NULL)",
                      (row["document_id"],))
        return True


def clear_all() -> int:
    """Delete every property and document. Returns how many properties were removed."""
    with get_conn() as c:
        n = c.execute("SELECT COUNT(*) FROM properties").fetchone()[0]
        c.execute("DELETE FROM properties")
        c.execute("DELETE FROM documents")
        return n
