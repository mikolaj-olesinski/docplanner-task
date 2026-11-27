import argparse
import logging
import os
from urllib.parse import quote

import mysql.connector
from celery import Celery
from celery.exceptions import Reject
from kombu import Exchange, Queue
from mysql.connector import errorcode

from sources import SOURCES, read_source

JOB_QUEUE = "listings.import"
FAILED_QUEUE = "listings.failed"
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
jobs = Queue(
    JOB_QUEUE,
    Exchange("listings", type="topic"),
    routing_key=JOB_QUEUE,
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
    task_queues=(jobs,),
    task_default_queue=JOB_QUEUE,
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


def store_run(run_id, source, attempts, batch=None, error=None):
    fetched = batch.fetched if batch else 0
    saved = len(batch.listings) if batch else 0
    rejected = batch.rejected if batch else 0
    status = "succeeded" if batch else "failed"

    with database() as connection, connection.cursor() as cursor:
        try:
            cursor.execute(
                """
                INSERT INTO import_runs (id, source, status, attempts, fetched, saved, rejected, error_message)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (run_id, source, status, attempts, fetched, saved, rejected, error),
            )
        except mysql.connector.IntegrityError as exc:
            if exc.errno != errorcode.ER_DUP_ENTRY:
                raise
            cursor.execute("SELECT status FROM import_runs WHERE id = %s", (run_id,))
            return cursor.fetchone()[0]

        if saved:
            cursor.executemany(
                """
                INSERT INTO listings (source, external_id, title, price_pln)
                VALUES (%s, %s, %s, %s) AS incoming
                ON DUPLICATE KEY UPDATE title = incoming.title, price_pln = incoming.price_pln
                """,
                [(source, *listing) for listing in batch.listings],
            )
        connection.commit()
    return status


class SourceUnavailable(Exception):
    pass


@app.task(
    name="listings.import_source",
    bind=True,
    acks_late=True,
    acks_on_failure=False,
    reject_on_worker_lost=True,
    max_retries=2,
)
def import_source(self, source, fail_attempts=0):
    attempt = self.request.retries + 1
    try:
        if attempt <= fail_attempts:
            raise SourceUnavailable("Simulated source outage")
        store_run(self.request.id, source, attempt, batch=read_source(source))
    except (SourceUnavailable, mysql.connector.Error) as exc:
        retryable = isinstance(exc, (SourceUnavailable, mysql.connector.OperationalError))
        if isinstance(exc, mysql.connector.Error):
            retryable = retryable or exc.errno in TRANSIENT_DB_ERRORS
        if retryable and self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=2 * attempt) from exc
        try:
            status = store_run(self.request.id, source, attempt, error=str(exc)[:255])
        except mysql.connector.Error:
            logging.getLogger(__name__).exception("Could not record terminal import failure")
        else:
            if status == "succeeded":
                return
        raise Reject(str(exc), requeue=False) from exc


def enqueue(source, fail_attempts=0):
    with app.producer_or_acquire() as producer:
        failed_jobs.bind(producer.channel).declare()
        return import_source.apply_async(args=(source, fail_attempts), producer=producer).id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Enqueue a synthetic listings import.")
    parser.add_argument("source", choices=SOURCES)
    parser.add_argument("--fail-attempts", type=int, choices=range(4), default=0)
    args = parser.parse_args()
    print(enqueue(args.source, args.fail_attempts))
