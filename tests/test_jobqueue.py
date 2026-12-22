"""The copy queue: jobs run one by one, each starts when the one before ends."""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jobqueue


class FakeJob:
    """Waits until the test lets it finish (or it is cancelled)."""
    log = []
    running_now = 0
    max_parallel = 0

    def __init__(self, item):
        self.name = item["src"]
        self.end_with = item.get("end", "done")
        self.release = threading.Event()
        self.cancel_flag = threading.Event()
        self.state = "checking"
        self.done_bytes = 10
        self.done_files = 2

    def run(self):
        cls = FakeJob
        cls.running_now += 1
        cls.max_parallel = max(cls.max_parallel, cls.running_now)
        cls.log.append("start " + self.name)
        self.state = "running"
        while not (self.release.is_set() or self.cancel_flag.is_set()):
            time.sleep(0.005)
        self.state = "cancelled" if self.cancel_flag.is_set() else self.end_with
        cls.log.append("end " + self.name)
        cls.running_now -= 1

    def cancel(self):
        self.cancel_flag.set()

    def snapshot(self):
        return {"state": self.state, "message": "", "done_files": self.done_files, "skipped": 0,
                "error_count": 1 if self.end_with == "failed" else 0,
                "done_bytes": self.done_bytes, "elapsed": 1.5}


def wait_for(cond, seconds=3):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


def item(name, **extra):
    d = {"src": name, "dst": "D:/to", "mode": "copy", "clash": "keep", "meta": {"name": name}}
    d.update(extra)
    return d


class QueueTest(unittest.TestCase):
    def setUp(self):
        FakeJob.log = []
        FakeJob.running_now = 0
        FakeJob.max_parallel = 0
        self.jobs = {}

        def make(it):
            j = FakeJob(it)
            self.jobs[it["src"]] = j
            return j
        self.q = jobqueue.JobQueue(make)

    def finish(self, name):
        self.assertTrue(wait_for(lambda: name in self.jobs and self.jobs[name].state == "running"))
        self.jobs[name].release.set()

    def test_nothing_ran_yet(self):
        self.assertIsNone(self.q.status())
        self.assertFalse(self.q.busy())

    def test_first_job_starts_at_once(self):
        _, started = self.q.add(item("a"))
        self.assertTrue(started)
        self.assertTrue(wait_for(lambda: FakeJob.log == ["start a"]))
        self.finish("a")
        self.assertTrue(wait_for(lambda: not self.q.busy()))

    def test_jobs_run_one_by_one_in_order(self):
        self.q.add(item("a"))
        _, s2 = self.q.add(item("b"))
        _, s3 = self.q.add(item("c"))
        self.assertFalse(s2)
        self.assertFalse(s3)
        self.assertTrue(wait_for(lambda: FakeJob.log == ["start a"]))
        self.assertEqual([q["name"] for q in self.q.status()["queue"]], ["b", "c"])
        self.finish("a")
        self.assertTrue(wait_for(lambda: "start b" in FakeJob.log))
        self.assertNotIn("start c", FakeJob.log)
        self.finish("b")
        self.finish("c")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        self.assertEqual(FakeJob.log, ["start a", "end a", "start b", "end b", "start c", "end c"])
        self.assertEqual(FakeJob.max_parallel, 1)

    def test_no_gap_between_jobs(self):
        """While the line goes on, the window never sees "finished" with nothing next."""
        self.q.add(item("a"))
        self.q.add(item("b"))
        self.assertTrue(wait_for(lambda: FakeJob.log == ["start a"]))
        self.jobs["a"].release.set()
        seen = []
        end = time.time() + 2
        while time.time() < end and "start b" not in FakeJob.log:
            s = self.q.status()
            seen.append((s["job_id"], s["state"], s["more"]))
        for job_id, state, more in seen:
            if state == "done":
                self.assertTrue(more)
        self.finish("b")

    def test_status_has_meta_and_job_id(self):
        i, _ = self.q.add(item("a", meta={"name": "a", "bytes": 5}))
        self.assertTrue(wait_for(lambda: self.q.status() is not None))
        s = self.q.status()
        self.assertEqual(s["job_id"], i)
        self.assertEqual(s["meta"]["bytes"], 5)
        self.finish("a")

    def test_remove_a_waiting_job(self):
        self.q.add(item("a"))
        ib, _ = self.q.add(item("b"))
        self.q.add(item("c"))
        self.assertTrue(self.q.remove(ib))
        self.assertFalse(self.q.remove(ib))          # already gone
        self.finish("a")
        self.finish("c")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        self.assertNotIn("start b", FakeJob.log)

    def test_the_running_job_cannot_be_removed(self):
        ia, _ = self.q.add(item("a"))
        self.assertTrue(wait_for(lambda: FakeJob.log == ["start a"]))
        self.assertFalse(self.q.remove(ia))
        self.finish("a")

    def test_clear_drops_only_the_waiting_ones(self):
        self.q.add(item("a"))
        self.q.add(item("b"))
        self.q.add(item("c"))
        self.assertEqual(self.q.clear(), 2)
        self.assertEqual(self.q.status()["queue"], [])
        self.finish("a")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        self.assertEqual(FakeJob.log, ["start a", "end a"])

    def test_cancel_goes_on_with_the_next_job(self):
        self.q.add(item("a"))
        self.q.add(item("b"))
        self.assertTrue(wait_for(lambda: FakeJob.log == ["start a"]))
        self.q.cancel()
        self.assertTrue(wait_for(lambda: "start b" in FakeJob.log))
        self.finish("b")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        b = self.q.status()["batch"]
        self.assertEqual((b["jobs"], b["ok"], b["stopped"]), (2, 1, 1))

    def test_a_failed_job_does_not_stop_the_line(self):
        self.q.add(item("a", end="failed"))
        self.q.add(item("b"))
        self.finish("a")
        self.finish("b")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        b = self.q.status()["batch"]
        self.assertEqual((b["jobs"], b["ok"], b["problems"]), (2, 1, 1))
        self.assertEqual(b["bytes"], 20)

    def test_batch_counts_the_last_job_as_soon_as_it_ends(self):
        self.q.add(item("a"))
        self.finish("a")
        self.assertTrue(wait_for(lambda: self.q.status()["state"] == "done"))
        self.assertEqual(self.q.status()["batch"]["jobs"], 1)

    def test_a_new_run_after_the_line_emptied_starts_fresh(self):
        self.q.add(item("a"))
        self.finish("a")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        _, started = self.q.add(item("b"))
        self.assertTrue(started)
        self.finish("b")
        self.assertTrue(wait_for(lambda: not self.q.busy()))
        self.assertEqual(self.q.status()["batch"]["jobs"], 1)

    def test_listing_is_dropped_for_waiting_jobs(self):
        got = {}
        q = jobqueue.JobQueue(lambda it: got.setdefault(it["src"], it) and FakeJob(it))
        q.add(item("a", listing="L1"))
        q.add(item("b", listing="L2"))
        self.assertTrue(wait_for(lambda: "a" in got))
        self.assertEqual(got["a"].get("listing"), "L1")
        self.assertTrue(q.status() is not None)
        q.cancel()
        self.assertTrue(wait_for(lambda: "b" in got))
        self.assertNotIn("listing", got["b"])
        q.cancel()
        self.assertTrue(wait_for(lambda: not q.busy()))


if __name__ == "__main__":
    unittest.main()
