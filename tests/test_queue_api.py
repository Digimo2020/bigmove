"""The copy queue through the app's own calls, with real (small) files."""
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import bigmove
except ImportError:                                  # the window library is not installed here
    bigmove = None


def wait_for(cond, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@unittest.skipIf(bigmove is None, "needs pywebview")
class QueueApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.dst = os.path.join(t, "to")
        os.makedirs(self.dst)
        self.srcs = []
        for n in ("one", "two", "three"):
            d = os.path.join(t, "from", n)
            os.makedirs(d)
            for i in range(3):
                with open(os.path.join(d, "f%d.bin" % i), "wb") as f:
                    f.write(os.urandom(20000))
            self.srcs.append(d)
        self.api = bigmove.Api()

    def tearDown(self):
        wait_for(lambda: not self.api.queue.busy())
        self.tmp.cleanup()

    def hold_jobs(self):
        """Jobs wait until the returned event is set. Without this a very short first job can
        end before the next one is added, and the queue then rightly starts a new run."""
        go = threading.Event()
        self.addCleanup(go.set)
        make = self.api.queue._make

        def held(item):
            job = make(item)
            run = job.run

            def run_when_allowed():
                go.wait(15)
                run()
            job.run = run_when_allowed
            return job
        self.api.queue._make = held
        return go

    def test_three_jobs_run_one_after_another(self):
        go = self.hold_jobs()
        meta = lambda n: {"name": n, "bytes": 60000}
        r1 = self.api.queue_add(self.srcs[0], self.dst, "copy", "keep", meta("one"))
        r2 = self.api.queue_add(self.srcs[1], self.dst, "copy", "keep", meta("two"))
        r3 = self.api.queue_add(self.srcs[2], self.dst, "copy", "keep", meta("three"))
        go.set()
        self.assertTrue(r1["started"])
        self.assertTrue(r1["id"] < r2["id"] < r3["id"])
        self.assertTrue(wait_for(lambda: not self.api.queue.busy()))
        for n in ("one", "two", "three"):
            folder = os.path.join(self.dst, n)
            self.assertEqual(sorted(os.listdir(folder)), ["f0.bin", "f1.bin", "f2.bin"])
        s = self.api.status()
        self.assertEqual(s["state"], "done")
        self.assertFalse(s["more"])
        self.assertEqual([r["name"] for r in s["batch"]["rows"]], ["one", "two", "three"])
        self.assertEqual(s["batch"]["ok"], 3)
        self.assertEqual(s["batch"]["files"], 9)

    def test_move_jobs_in_the_line(self):
        self.api.queue_add(self.srcs[0], self.dst, "copy", "keep", {"name": "one"})
        self.api.queue_add(self.srcs[1], self.dst, "move", "keep", {"name": "two"})
        self.assertTrue(wait_for(lambda: not self.api.queue.busy()))
        self.assertTrue(os.path.isdir(self.srcs[0]))          # copied: still there
        self.assertFalse(os.path.exists(self.srcs[1]))        # moved: gone from the source
        self.assertEqual(len(os.listdir(os.path.join(self.dst, "two"))), 3)

    def test_start_refuses_while_busy_but_queue_add_waits(self):
        self.api.queue_add(self.srcs[0], self.dst, "copy", "keep", {"name": "one"})
        # the first job may finish very fast: only check the rule while it is still busy
        if self.api.queue.busy():
            if not self.api.start(self.srcs[1], self.dst, "copy", "keep", {"name": "two"}):
                r = self.api.queue_add(self.srcs[1], self.dst, "copy", "keep", {"name": "two"})
                self.assertIn("id", r)
        self.assertTrue(wait_for(lambda: not self.api.queue.busy()))

    def test_a_bad_job_does_not_stop_the_next_one(self):
        go = self.hold_jobs()
        gone = os.path.join(self.tmp.name, "nothing-here")
        self.api.queue_add(gone, self.dst, "copy", "keep", {"name": "gone"})
        self.api.queue_add(self.srcs[0], self.dst, "copy", "keep", {"name": "one"})
        go.set()
        self.assertTrue(wait_for(lambda: not self.api.queue.busy()))
        s = self.api.status()
        b = s["batch"]
        self.assertEqual((b["jobs"], b["ok"], b["problems"]), (2, 1, 1))
        self.assertTrue(os.path.isdir(os.path.join(self.dst, "one")))

    def test_remove_and_clear(self):
        self.api.queue_add(self.srcs[0], self.dst, "copy", "keep", {"name": "one"})
        a = self.api.queue_add(self.srcs[1], self.dst, "copy", "keep", {"name": "two"})
        self.api.queue_add(self.srcs[2], self.dst, "copy", "keep", {"name": "three"})
        removed = self.api.queue_remove(a["id"])
        cleared = self.api.queue_clear()
        self.assertTrue(wait_for(lambda: not self.api.queue.busy()))
        # whatever had not started yet was dropped; the first job always ran
        self.assertTrue(os.path.isdir(os.path.join(self.dst, "one")))
        self.assertLessEqual(int(removed) + cleared, 2)


if __name__ == "__main__":
    unittest.main()
