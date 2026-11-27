import time
import unittest

from pipeline import FAILED_QUEUE, app, database, enqueue, failed_jobs, store_run


def query(sql, params=()):
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def wait_for(fetch, predicate=bool, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fetch()
        if predicate(value):
            return value
        time.sleep(0.25)
    raise AssertionError(f"Expected state did not arrive. Last result was {value!r}")


def result(task_id):
    return wait_for(lambda: query(
        "SELECT status, attempts, fetched, saved, rejected FROM import_runs WHERE id = %s",
        (task_id,),
    ))[0]


def failed_queue_size():
    with app.connection_for_write() as connection:
        channel = connection.default_channel
        failed_jobs.bind(channel).declare()
        return channel.queue_declare(queue=FAILED_QUEUE, passive=True).message_count


class ImportPipelineTests(unittest.TestCase):
    def test_import_retry_replay_and_dead_letter(self):
        first = enqueue("sample-a")
        recovered = enqueue("sample-b", fail_attempts=1)
        self.assertEqual(result(first), ("succeeded", 1, 3, 2, 1))
        self.assertEqual(store_run(first, "sample-a", 3, error="Duplicate delivery"), "succeeded")
        self.assertEqual(result(first), ("succeeded", 1, 3, 2, 1))
        self.assertEqual(result(recovered), ("succeeded", 2, 2, 2, 0))

        replay = enqueue("sample-a")
        self.assertEqual(result(replay), ("succeeded", 1, 3, 2, 1))
        self.assertEqual(
            query("SELECT source, COUNT(*) FROM listings WHERE source IN ('sample-a', 'sample-b') GROUP BY source ORDER BY source"),
            [("sample-a", 2), ("sample-b", 2)],
        )

        before = failed_queue_size()
        failed = enqueue("sample-a", fail_attempts=3)
        self.assertEqual(result(failed), ("failed", 3, 0, 0, 0))
        self.assertEqual(wait_for(failed_queue_size, lambda size: size > before), before + 1)

    def test_unexpected_task_exception_reaches_dead_letter_queue(self):
        before = failed_queue_size()
        enqueue("unregistered")
        self.assertEqual(wait_for(failed_queue_size, lambda size: size > before), before + 1)
