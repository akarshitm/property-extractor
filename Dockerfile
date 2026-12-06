FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY sample_pdfs ./sample_pdfs

# run as a non-root user; the database lives on a writable path
RUN useradd -m appuser && mkdir -p /data && chown appuser /data
USER appuser
ENV DB_PATH=/data/app.db PORT=8080

EXPOSE 8080
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
