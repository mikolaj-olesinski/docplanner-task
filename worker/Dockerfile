FROM python:3.14.10-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home worker && mkdir -p /data/photos && chown worker /data/photos
COPY *.py ./
COPY fixtures ./fixtures
USER worker

# Each container serves one source queue, named by LISTINGS_QUEUE, one job at a time.
ENV LISTINGS_QUEUE=listings.import.otodom
CMD ["sh", "-c", "exec celery -A pipeline worker --loglevel=INFO --concurrency=1 -Q \"$LISTINGS_QUEUE\""]
