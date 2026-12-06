FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY sample_pdfs ./sample_pdfs

# run as a non-root user; the database lives on a writable path
RUN useradd -m -u 1000 appuser
USER appuser
# Hugging Face Spaces expects port 7860; the database lives in /tmp (writable there)
ENV DB_PATH=/tmp/app.db PORT=7860 SEED_SAMPLE_DATA=1

EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
