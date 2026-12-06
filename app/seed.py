"""Optional demo data, loaded only when SEED_SAMPLE_DATA=1 and the database is empty.
These rows are the extraction results for the fake sample PDFs; no LLM call is made.
One row is left 'pending' so the review queue has something to show."""
import os
from . import db

SAMPLES = [
    ("harbour_view_apt_12.pdf", dict(address="Apartment 12, 88 Wharf Road", suburb="Docklands", developer="Bluewater Developments",
        price_aud=685000, bedrooms=2, bathrooms=2, completion_date="2027-03-31",
        confidence=1.0, source_quote="Price: $685,000"), None),
    ("greenfield_townhouse_4.pdf", dict(address="Lot 4, 21 Orchard Lane", suburb="Tarneit", developer="Oakline Homes",
        price_aud=749900, bedrooms=3, bathrooms=2, completion_date="2026-12-31",
        confidence=0.95, source_quote="From $749,900"), None),
    ("skyline_studio_2205.pdf", dict(address="Unit 2205, 400 Collins Street", suburb="Melbourne", developer="Apex Urban",
        price_aud=455000, bedrooms=0, bathrooms=1, completion_date="2026-09-15",
        confidence=1.0, source_quote="Price $455,000"), None),
    ("riverside_villa_9.pdf", dict(address="9 Willow Crescent", suburb="Werribee", developer="Riverstone Group",
        price_aud=892000, bedrooms=4, bathrooms=2, completion_date="2027-06-30",
        confidence=1.0, source_quote="Price: $892,000"), None),
    ("messy_listing_7.pdf", dict(address="7/15 Park St", suburb="Footscray", developer=None,
        price_aud=520000, bedrooms=2, bathrooms=1, completion_date=None,
        confidence=0.9, source_quote="asking approx $520k"), "missing developer, completion_date"),
]


SAMPLE_RULES = [   # sample values for the demo; real rates would come from the business
    ("Bluewater Developments", 4.0, 50.0),
    ("Oakline Homes", 3.5, 40.0),
    ("Apex Urban", 4.2, 50.0),
    ("Riverstone Group", 3.0, 50.0),
]


def seed_if_empty():
    if os.getenv("SEED_SAMPLE_DATA") != "1":
        return
    with db.get_conn() as c:
        if c.execute("SELECT COUNT(*) FROM documents").fetchone()[0] > 0:
            return
    for dev, comm, share in SAMPLE_RULES:
        db.upsert_rule(dev, comm, share)
    for filename, prop, reason in SAMPLES:
        doc_id = db.add_document(filename, "needs_review" if reason else "processed")
        db.upsert_property(prop, doc_id, review_status="pending" if reason else "approved", review_reason=reason)
