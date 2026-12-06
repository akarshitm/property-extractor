"""Accuracy check: run the extractor on the sample PDFs and compare with known answers.
Usage: python scripts/evaluate.py     (calls the real LLM, uses fake PDFs only; does not touch the database)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pdfplumber
from app.llm import extract_property

SKIP = object()   # field is ambiguous in the document, so it is not scored
ROOT = Path(__file__).resolve().parent.parent / "sample_pdfs"

GOLDEN = {
 "harbour_view_apt_12.pdf": dict(address="Apartment 12, 88 Wharf Road", suburb="Docklands", developer="Bluewater Developments",
     price_aud=685000, bedrooms=2, bathrooms=2, completion_date="2027-03-31", cashback_aud=12000),
 "greenfield_townhouse_4.pdf": dict(address="Lot 4, 21 Orchard Lane", suburb="Tarneit", developer="Oakline Homes",
     price_aud=749900, bedrooms=3, bathrooms=SKIP, completion_date=SKIP, cashback_aud=9500),   # "2.5 bath", "Q4 2026"
 "skyline_studio_2205.pdf": dict(address="Unit 2205, 400 Collins Street", suburb="Melbourne", developer="Apex Urban",
     price_aud=455000, bedrooms=0, bathrooms=1, completion_date="2026-09-15", cashback_aud=6000),
 "riverside_villa_9.pdf": dict(address="9 Willow Crescent", suburb="Werribee", developer="Riverstone Group",
     price_aud=892000, bedrooms=4, bathrooms=2, completion_date=SKIP, cashback_aud=None),      # "June 2027"
 "messy_listing_7.pdf": dict(address="7/15 Park St", suburb="Footscray", developer=None,
     price_aud=520000, bedrooms=2, bathrooms=1, completion_date=None, cashback_aud=None),
}


def norm(v):
    return v.strip().lower() if isinstance(v, str) else v


def main():
    total = correct = 0
    by_field = {}
    for name, truth in GOLDEN.items():
        with pdfplumber.open(ROOT / name) as pdf:
            text = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
        got = extract_property(text).model_dump()
        wrong = []
        for field, want in truth.items():
            if want is SKIP:
                continue
            ok = norm(got[field]) == norm(want)
            total += 1; correct += ok
            c, t = by_field.get(field, (0, 0)); by_field[field] = (c + ok, t + 1)
            if not ok:
                wrong.append(f"{field}: expected {want!r}, got {got[field]!r}")
        print(f"{name}: {'OK' if not wrong else 'MISMATCH'}")
        for w in wrong:
            print("    -", w)
    print("\nPer-field accuracy:")
    for f, (c, t) in by_field.items():
        print(f"  {f:16s} {c}/{t}")
    print(f"\nOverall: {correct}/{total} fields correct ({100 * correct / total:.0f}%) on {len(GOLDEN)} fake documents")


if __name__ == "__main__":
    main()
