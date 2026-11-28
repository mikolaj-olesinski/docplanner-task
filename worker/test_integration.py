"""Compose integration tests. They use the offline fixtures, so they never contact the live sites."""

import time
import unittest

from pipeline import FAILED_QUEUE, app, database, enqueue, failed_jobs, store_run
from sources import SOURCES


def query(sql, params=()):
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def wait_for(fetch, predicate=bool, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fetch()
        if predicate(value):
            return value
        time.sleep(0.25)
    raise AssertionError(f"Expected state did not arrive. Last result was {value!r}")


def result(task_id):
    return wait_for(
        lambda: query(
            "SELECT status, attempts, fetched, saved, rejected, worker FROM import_runs WHERE id = %s",
            (task_id,),
        )
    )[0]


def failed_queue_size():
    with app.connection_for_write() as connection:
        channel = connection.default_channel
        failed_jobs.bind(channel).declare()
        return channel.queue_declare(queue=FAILED_QUEUE, passive=True).message_count


class ImportPipelineTests(unittest.TestCase):
    def test_each_source_is_imported_by_its_own_worker_with_retry_replay_and_dead_letter(self):
        otodom = enqueue("otodom", offline=True)
        olx = enqueue("olx", fail_attempts=1, offline=True)

        status, attempts, fetched, saved, rejected, worker = result(otodom)
        self.assertEqual((status, attempts, fetched, saved, rejected), ("succeeded", 1, 3, 2, 1))
        self.assertIn("worker-otodom", worker)
        self.assertEqual(store_run(otodom, "otodom", 3, error="Duplicate delivery"), "succeeded")

        status, attempts, fetched, saved, rejected, worker = result(olx)
        self.assertEqual((status, attempts, fetched, saved, rejected), ("succeeded", 2, 2, 2, 0))
        self.assertIn("worker-olx", worker)

        replay = enqueue("otodom", offline=True)
        self.assertEqual(result(replay)[:5], ("succeeded", 1, 3, 2, 1))
        self.assertEqual(
            query(
                "SELECT source, COUNT(*) FROM listings WHERE external_id IN "
                "('9000001', '9000002', '8000001', '8000002') GROUP BY source ORDER BY source"
            ),
            [("olx", 2), ("otodom", 2)],
        )
        self.assertEqual(
            query(
                "SELECT l.source, l.external_id FROM listings l "
                "JOIN listings o ON o.cross_listing_ref = CONCAT(l.source, ':', l.external_id)"
            ),
            [("olx", "8000002")],
        )

        # Offline imports record photo URLs without downloading, and a replay does not duplicate them.
        self.assertEqual(
            query(
                "SELECT l.external_id, p.position, p.local_path FROM listing_photos p "
                "JOIN listings l ON l.id = p.listing_id WHERE l.external_id IN ('9000001', '8000001') "
                "ORDER BY l.external_id, p.position"
            ),
            [("8000001", 0, None), ("9000001", 0, None), ("9000001", 1, None)],
        )

        before = failed_queue_size()
        failed = enqueue("otodom", fail_attempts=3, offline=True)
        self.assertEqual(result(failed)[:5], ("failed", 3, 0, 0, 0))
        self.assertEqual(wait_for(failed_queue_size, lambda size: size > before), before + 1)

    def test_unexpected_task_exception_reaches_dead_letter_queue(self):
        before = failed_queue_size()
        enqueue("unregistered", queue=SOURCES["olx"].queue)
        self.assertEqual(wait_for(failed_queue_size, lambda size: size > before), before + 1)
