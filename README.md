# Property Brochure Extractor

Upload a property brochure PDF. An LLM extracts the details as validated JSON, they are saved to a database, and a dashboard shows live totals.

```
PDF upload -> pdfplumber text -> Gemini (JSON schema) -> Pydantic validation (+ retry) -> SQLite upsert -> SQL aggregates -> dashboard
```

## Run
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # then put your Gemini key in .env
.\.venv\Scripts\python scripts\make_fake_pdfs.py   # optional: fake sample brochures
.\.venv\Scripts\uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000 and upload a PDF from `sample_pdfs/`. API docs: `/docs`.

## Design decisions
- **Structured output + validation:** the model must return JSON matching `PropertyDoc`; business rules (price > 0, cashback <= price) are checked in code, and a failed check is sent back to the model for up to 3 retries.
- **Reliability:** every extraction carries `confidence` and a `source_quote`; low confidence (< 0.6) is flagged `needs_review`.
- **Human oversight:** extractions with low confidence (< 0.8) or 2+ missing optional fields are held in a review queue, excluded from dashboard totals, and only counted after a person approves (optionally with edits) or rejects them.
- **Error handling:** invalid JSON is retried with the validation error fed back (3 tries); rate-limit/server errors (429/5xx) are retried with exponential backoff, while bad-key/bad-model errors fail fast.
- **Money figures are calculated in code, not by the AI:** the model only extracts price and developer. Estimated cashback = price x commission % x buyer share %, using an editable `commission_rules` table (sample values; a `(default)` rule covers unknown developers). Changing a rule recalculates every property.
- **Idempotency:** properties are upserted on `address`, so re-uploading a brochure never creates duplicates.
- **Prompt injection:** document text is treated as data; the system prompt tells the model to ignore instructions inside it (tested with a brochure containing one).
- **Secrets:** the API key lives in `.env` (git-ignored). Swap providers in `app/llm.py` via `LLM_PROVIDER`.

## Evaluate accuracy
`python scripts/evaluate.py` runs the extractor on the sample PDFs and compares against known answers. Last run: 31/32 scored fields correct on 5 fake documents (the miss: the model dropped the "Unit 2205," prefix from an address). Results vary slightly between runs. Small, easy sample: treat it as a regression check, not a benchmark.

## Known limits / next steps
- Scanned PDFs (no text layer) are rejected; add OCR or a vision model.
- Extraction log with token/cost tracking, golden-set accuracy report, PostgreSQL, Docker.
- Bathroom counts like "2.5" are stored as whole numbers.
