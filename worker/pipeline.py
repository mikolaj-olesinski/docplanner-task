import argparse
import json
import logging
import os
from datetime import UTC, datetime
from urllib.parse import quote

import mysql.connector
import photos
from celery import Celery
from celery.exceptions import Reject
from kombu import Exchange, Queue
from mysql.connector import errorcode
from sources import SOURCES, read_source
from web import SourceUnavailable

FAILED_QUEUE = "listings.failed"
ENRICH_QUEUE = "listings.enrich"
ENRICH_TASK = "listings.enrich"
TRANSIENT_DB_ERRORS = {
    errorcode.CR_CONNECTION_ERROR,
    errorcode.CR_CONN_HOST_ERROR,
    errorcode.CR_UNKNOWN_HOST,
    errorcode.CR_SERVER_GONE_ERROR,
    errorcode.CR_SERVER_LOST,
    errorcode.CR_SERVER_LOST_EXTENDED,
    errorcode.ER_SERVER_SHUTDOWN,
    errorcode.ER_LOCK_DEADLOCK,
    errorcode.ER_LOCK_WAIT_TIMEOUT,
}
# A topic exchange lets RabbitMQ handle retry delays natively.
listings_exchange = Exchange("listings", type="topic")
# One durable queue per source, so a slow or failing source never delays the other one.
job_queues = tuple(
    Queue(
        source.queue,
        listings_exchange,
        routing_key=source.queue,
        queue_arguments={
            "x-queue-type": "quorum",
            "x-dead-letter-exchange": "listings.dead",
            "x-dead-letter-routing-key": FAILED_QUEUE,
            "x-dead-letter-strategy": "at-least-once",
            "x-overflow": "reject-publish",
        },
    )
    for source in SOURCES.values()
)
# Enrichment calls a paid LLM, so it has its own queue and worker and never slows an import.
enrich_queue = Queue(
    ENRICH_QUEUE,
    listings_exchange,
    routing_key=ENRICH_QUEUE,
    queue_arguments={
        "x-queue-type": "quorum",
        "x-dead-letter-exchange": "listings.dead",
        "x-dead-letter-routing-key": FAILED_QUEUE,
        "x-dead-letter-strategy": "at-least-once",
        "x-overflow": "reject-publish",
    },
)
failed_jobs = Queue(
    FAILED_QUEUE,
    Exchange("listings.dead", type="direct"),
    routing_key=FAILED_QUEUE,
    queue_arguments={"x-queue-type": "quorum"},
)

rabbit_user = quote(os.environ["RABBITMQ_USER"], safe="")
rabbit_password = quote(os.environ["RABBITMQ_PASSWORD"], safe="")
app = Celery("listings", broker=f"amqp://{rabbit_user}:{rabbit_password}@rabbitmq:5672//")
app.conf.update(
    task_queues=(*job_queues, enrich_queue),
    task_default_queue=job_queues[0].name,
    task_default_delivery_mode="persistent",
    task_create_missing_queues=False,
    task_ignore_result=True,
    broker_transport_options={"confirm_publish": True},
    worker_prefetch_multiplier=1,
)


def database():
    return mysql.connector.connect(
        host="mysql",
        user="listings_worker",
        password=os.environ["MYSQL_PASSWORD"],
        database="listings",
        time_zone="+00:00",
        connection_timeout=5,
        use_pure=True,
    )


LISTING_COLUMNS = (
    "external_id",
    "url",
    "title",
    "description",
    "city",
    "district",
    "latitude",
    "longitude",
    "price_pln",
    "price_per_m2_pln",
    "area_m2",
    "rooms",
    "floor",
    "market",
    "advertiser_type",
    "cross_listing_ref",
    "published_at",
)
UPSERT_LISTING = f"""
    INSERT INTO listings (source, {", ".join(LISTING_COLUMNS)}, source_fields, last_run_id)
    VALUES (%s, {", ".join(["%s"] * len(LISTING_COLUMNS))}, %s, %s) AS incoming
    ON DUPLICATE KEY UPDATE
        {", ".join(f"{column} = incoming.{column}" for column in LISTING_COLUMNS[1:])},
        source_fields = incoming.source_fields,
        last_run_id = incoming.last_run_id
"""


def listing_row(source, run_id, listing):
    values = tuple(getattr(listing, column) for column in LISTING_COLUMNS)
    return (source, *values, json.dumps(listing.source_fields, ensure_ascii=False), run_id)


def store_run(
    run_id, source, attempts, batch=None, error=None, worker=None, started_at=None, photo_map=None
):
    photo_map = photo_map or {}
    photos_saved = sum(
        photo.local_path is not None for items in photo_map.values() for photo in items
    )
    fetched = batch.fetched if batch else 0
    saved = len(batch.listings) if batch else 0
    rejected = batch.rejected if batch else 0
    status = "succeeded" if batch else "failed"

    with database() as connection, connection.cursor() as cursor:
        try:
            cursor.execute(
                """
                INSERT INTO import_runs
                    (id, source, status, attempts, fetched, saved, rejected, photos_saved,
                     error_message, worker, started_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    run_id,
                    source,
                    status,
                    attempts,
                    fetched,
                    saved,
                    rejected,
                    photos_saved,
                    error,
                    worker,
                    started_at,
                ),
            )
        except mysql.connector.IntegrityError as exc:
            if exc.errno != errorcode.ER_DUP_ENTRY:
                raise
            cursor.execute("SELECT status FROM import_runs WHERE id = %s", (run_id,))
            return cursor.fetchone()[0]

        if saved:
            cursor.executemany(
                UPSERT_LISTING, [listing_row(source, run_id, item) for item in batch.listings]
            )
            replace_photos(cursor, source, photo_map)
        connection.commit()
    return status


def replace_photos(cursor, source, photo_map):
    """Make each listing's photo rows match the latest import."""
    if not photo_map:
        return
    external_ids = list(photo_map)
    placeholders = ", ".join(["%s"] * len(external_ids))
    cursor.execute(
        f"SELECT external_id, id FROM listings WHERE source = %s AND external_id IN ({placeholders})",
        (source, *external_ids),
    )
    listing_ids = dict(cursor.fetchall())
    cursor.execute(
        f"DELETE FROM listing_photos WHERE listing_id IN ({', '.join(['%s'] * len(listing_ids))})",
        tuple(listing_ids.values()),
    )
    rows = [
        (
            listing_ids[external_id],
            photo.position,
            photo.source_url,
            photo.local_path,
            photo.size_bytes,
        )
        for external_id, items in photo_map.items()
        for photo in items
    ]
    if rows:
        cursor.executemany(
            "INSERT INTO listing_photos (listing_id, position, source_url, local_path, size_bytes) "
            "VALUES (%s, %s, %s, %s, %s)",
            rows,
        )


@app.task(
    name="listings.import_source",
    bind=True,
    acks_late=True,
    acks_on_failure=False,
    reject_on_worker_lost=True,
    max_retries=2,
)
def import_source(self, source, fail_attempts=0, offline=False):
    attempt = self.request.retries + 1
    started_at = datetime.now(UTC).replace(tzinfo=None)
    try:
        if attempt <= fail_attempts:
            raise SourceUnavailable("Simulated source outage")
        batch = read_source(source, offline)
        # Photos are fetched before the database transaction, so the transaction stays short.
        fetch_photos = (
            photos.without_download if offline else lambda item: photos.download(source, item)
        )
        photo_map = {item.external_id: fetch_photos(item) for item in batch.listings}
        store_run(
            self.request.id,
            source,
            attempt,
            batch=batch,
            worker=self.request.hostname,
            started_at=started_at,
            photo_map=photo_map,
        )
        if not offline:
            request_enrichment()
    except (SourceUnavailable, mysql.connector.Error) as exc:
        retryable = isinstance(exc, (SourceUnavailable, mysql.connector.OperationalError))
        if isinstance(exc, mysql.connector.Error):
            retryable = retryable or exc.errno in TRANSIENT_DB_ERRORS
        if retryable and self.request.retries < self.max_retries:
            # Name the queue explicitly: a retry would otherwise go to the default queue.
            queue = SOURCES[source].queue
            raise self.retry(
                exc=exc, countdown=2 * attempt, queue=queue, routing_key=queue
            ) from exc
        try:
            status = store_run(
                self.request.id,
                source,
                attempt,
                error=str(exc)[:255],
                worker=self.request.hostname,
                started_at=started_at,
            )
        except mysql.connector.Error:
            logging.getLogger(__name__).exception("Could not record terminal import failure")
        else:
            if status == "succeeded":
                return
        raise Reject(str(exc), requeue=False) from exc


def request_enrichment():
    """Ask the enrichment worker to process every offer that is new or changed. Fails quietly."""
    try:
        app.send_task(ENRICH_TASK, queue=ENRICH_QUEUE, routing_key=ENRICH_QUEUE)
    except Exception:  # The import is already committed; enrichment can be requested again by hand.
        logging.getLogger(__name__).exception("Could not queue enrichment")


def enqueue(source, fail_attempts=0, offline=False, queue=None):
    """Publish one import job to the source's queue and return its run ID."""
    queue = queue or SOURCES[source].queue
    with app.producer_or_acquire() as producer:
        failed_jobs.bind(producer.channel).declare()
        result = import_source.apply_async(
            args=(source, fail_attempts, offline), queue=queue, routing_key=queue, producer=producer
        )
        return result.id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Queue a listings import for one or more sources.")
    parser.add_argument("sources", nargs="+", choices=[*SOURCES, "all"])
    parser.add_argument(
        "--offline", action="store_true", help="read synthetic fixtures instead of the live site"
    )
    parser.add_argument(
        "--fail-attempts", type=int, choices=range(4), default=0, help="simulate source outages"
    )
    args = parser.parse_args()
    names = list(SOURCES) if "all" in args.sources else list(dict.fromkeys(args.sources))
    for name in names:
        print(name, enqueue(name, args.fail_attempts, args.offline))
