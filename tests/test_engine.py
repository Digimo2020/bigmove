"""Tests for the copy/move engine. Run with:  python -m unittest discover tests"""
import filecmp
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine


def tree(root):
    out = {}
    for r, dirs, files in os.walk(root):
        for d in dirs:
            out[os.path.relpath(os.path.join(r, d), root)] = None
        for f in files:
            p = os.path.join(r, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


class Folder(unittest.TestCase):
    """A small test folder (4 files, 2,800,010 bytes) and an empty destination."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.src = os.path.join(t, "from", "Photos")
        self.dst = os.path.join(t, "to")
        os.makedirs(os.path.join(self.src, "sub", "deep"))
        os.makedirs(os.path.join(self.src, "empty"))
        os.makedirs(self.dst)
        for name, size in [("a.jpg", 10), ("b ü.bin", 300_000), (os.path.join("sub", "c.txt"), 0),
                           (os.path.join("sub", "deep", "big.bin"), 2_500_000)]:
            with open(os.path.join(self.src, name), "wb") as f:
                f.write(os.urandom(size))
        self.before = tree(self.src)

        patcher = mock.patch.object(engine, "is_fast_drive", return_value=True)   # same method on every test machine
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def run_job(self, mode="copy", clash="keep", src=None):
        job = engine.Job(src or self.src, self.dst, mode, clash)
        job.run()
        return job.snapshot()


class EngineTest(Folder):
    def test_copy_folder_is_identical(self):
        s = self.run_job()
        self.assertEqual(s["state"], "done")
        self.assertEqual(s["done_files"], 4)
        self.assertEqual(s["done_bytes"], s["total_bytes"])
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)
        self.assertEqual(tree(self.src), self.before)          # original untouched

    def test_copy_without_instant_clone_is_identical(self):
        with mock.patch.object(engine, "ALLOW_CLONE", False):
            job = engine.Job(self.src, self.dst, "copy")
            job.run()
        self.assertEqual(job.state, "done")
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)
        if engine.NATIVE:                                   # the system copier really did the work
            self.assertEqual(job.native_files, 4)

    def test_usb_style_copy_is_identical(self):
        with mock.patch.object(engine, "is_fast_drive", return_value=False):
            s = self.run_job()
            with mock.patch.object(engine, "same_drive", return_value=False):
                s2 = self.run_job()
        self.assertEqual((s["state"], s2["state"]), ("done", "done"))
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)
        self.assertEqual(tree(os.path.join(self.dst, "Photos (2)")), self.before)

    def test_plain_loop_copy_is_identical(self):
        with mock.patch.object(engine, "NATIVE", None):
            s = self.run_job()
        self.assertEqual(s["state"], "done")
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_plain_loop_takes_over_when_system_copier_fails(self):
        def broken(src, tmp, size, on_total, cancel, clone_only=False):
            on_total(5)
            raise OSError("nope")
        with mock.patch.object(engine, "NATIVE", broken):
            s = self.run_job()
        self.assertEqual(s["state"], "done")
        self.assertEqual(s["done_bytes"], s["total_bytes"])
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    @unittest.skipUnless(engine.NATIVE, "no system copier on this platform")
    def test_cancel_inside_system_copier(self):
        big = os.path.join(self.tmp.name, "from", "huge.bin")
        with open(big, "wb") as f:
            f.write(os.urandom(1 << 20) * 96)
        with mock.patch.object(engine, "ALLOW_CLONE", False):
            job = engine.Job(big, self.dst, "copy")
            real_tick = job._tick

            def tick(n):
                real_tick(n)
                if n > 0:
                    job.cancel()                            # cancel as soon as data starts moving

            job._tick = tick
            job.run()
        self.assertEqual(job.state, "cancelled")
        self.assertEqual(os.listdir(self.dst), [])
        self.assertEqual(os.path.getsize(big), 96 << 20)

    def test_copy_is_independent_of_the_original(self):
        self.run_job()
        with open(os.path.join(self.src, "a.jpg"), "wb") as f:      # change the original afterwards
            f.write(b"changed")
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_copy_keeps_file_dates(self):
        f = os.path.join(self.src, "a.jpg")
        os.utime(f, (1_600_000_000, 1_600_000_000))
        self.run_job()
        self.assertEqual(int(os.path.getmtime(os.path.join(self.dst, "Photos", "a.jpg"))), 1_600_000_000)

    def test_copy_single_file(self):
        f = os.path.join(self.src, "b ü.bin")
        s = self.run_job(src=f)
        self.assertEqual(s["state"], "done")
        self.assertTrue(filecmp.cmp(f, os.path.join(self.dst, "b ü.bin"), shallow=False))

    def test_keep_both_adds_number(self):
        self.run_job()
        self.run_job(clash="keep")
        self.assertEqual(sorted(os.listdir(self.dst)), ["Photos", "Photos (2)"])
        self.assertEqual(tree(os.path.join(self.dst, "Photos (2)")), self.before)

    def test_skip_leaves_existing_files(self):
        self.run_job()
        target = os.path.join(self.dst, "Photos", "a.jpg")
        with open(target, "wb") as f:
            f.write(b"mine")
        s = self.run_job(clash="skip")
        self.assertEqual(s["skipped"], 4)
        with open(target, "rb") as f:
            self.assertEqual(f.read(), b"mine")

    def test_replace_overwrites(self):
        self.run_job()
        target = os.path.join(self.dst, "Photos", "a.jpg")
        with open(target, "wb") as f:
            f.write(b"old")
        self.run_job(clash="replace")
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_move_same_drive_is_instant(self):
        s = self.run_job(mode="move")
        self.assertEqual(s["state"], "done")
        self.assertTrue(s["instant"])
        self.assertFalse(os.path.exists(self.src))
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_move_other_drive_copies_then_deletes(self):
        with mock.patch.object(engine, "same_drive", return_value=False):
            s = self.run_job(mode="move")
        self.assertEqual(s["state"], "done")
        self.assertFalse(s["instant"])
        self.assertFalse(os.path.exists(self.src))
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_move_carries_on_and_keeps_only_the_failed_original(self):
        real = engine.Job._copy_one

        def broken(job, src, dst, size):
            if src.endswith("big.bin"):
                raise IOError("disk error")
            return real(job, src, dst, size)

        with mock.patch.object(engine, "same_drive", return_value=False), \
                mock.patch.object(engine, "RETRIES", 1), \
                mock.patch.object(engine.time, "sleep"), \
                mock.patch.object(engine.Job, "_copy_one", broken):
            s = self.run_job(mode="move")
        self.assertEqual(s["state"], "failed")
        self.assertEqual(s["error_count"], 1)
        remaining = [os.path.relpath(os.path.join(r, f), self.src) for r, _, fs in os.walk(self.src) for f in fs]
        self.assertEqual([os.path.basename(p) for p in remaining], ["big.bin"])   # only the failed one stays
        moved = [f for r, _, fs in os.walk(self.dst) for f in fs]
        self.assertEqual(len(moved), 3)
        self.assertIn("still in the original place", s["message"])
        self.assertEqual(s["done_bytes"], 2_800_010 - os.path.getsize(os.path.join(self.src, remaining[0])))

    def test_a_file_that_fails_once_is_tried_again(self):
        real = engine.Job._copy_bytes
        failed = []

        def hiccup(job, src, tmp, size):
            if src.endswith("big.bin") and not failed:
                failed.append(1)
                job._tick(1000)
                job._tick(-1000)
                raise IOError("USB hiccup")
            return real(job, src, tmp, size)

        with mock.patch.object(engine, "NATIVE", None), \
                mock.patch.object(engine.time, "sleep"), \
                mock.patch.object(engine.Job, "_copy_bytes", hiccup):
            s = self.run_job()
        self.assertEqual(s["state"], "done", s["message"])
        self.assertEqual(s["error_count"], 0)
        self.assertEqual(s["done_bytes"], 2_800_010)
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_cancel_leaves_no_half_file(self):
        with mock.patch.object(engine, "CHUNK", 1024), mock.patch.object(engine, "NATIVE", None):
            job = engine.Job(self.src, self.dst, "copy")
            real_tick = job._tick

            def slow_tick(n):
                real_tick(n)
                time.sleep(0.0005)

            job._tick = slow_tick
            t = threading.Thread(target=job.run)
            t.start()
            while t.is_alive() and job.snapshot()["done_bytes"] < 50_000:
                time.sleep(0.001)
            job.cancel()
            t.join()
        self.assertEqual(job.snapshot()["state"], "cancelled")
        left = [f for _, _, fs in os.walk(self.dst) for f in fs if f.endswith(engine.PART)]
        self.assertEqual(left, [])
        self.assertEqual(tree(self.src), self.before)

    def test_refuses_bad_destinations(self):
        self.assertIn("error", engine.check(self.src, os.path.join(self.src, "sub")))      # into itself
        self.assertIn("error", engine.check(self.src, os.path.dirname(self.src)))           # already there
        self.assertIn("error", engine.check(os.path.join(self.src, "nope"), self.dst))      # missing
        self.assertIn("error", engine.check(self.src, os.path.join(self.dst, "nope")))

    def test_refuses_when_drive_is_full(self):
        # Counted first (the window's list): refused before anything is written.
        listing = engine.scan(self.src)
        usage = mock.Mock(free=10, total=100, used=90)
        with mock.patch.object(engine, "same_drive", return_value=False), \
                mock.patch.object(engine.shutil, "disk_usage", return_value=usage):
            job = engine.Job(self.src, self.dst, "copy", "keep", listing)
            job.run()
        self.assertEqual(job.state, "failed")
        self.assertIn("space", job.message)
        self.assertEqual(os.listdir(self.dst), [])

    def test_stops_when_drive_fills_while_still_counting(self):
        # Started before counting finished: stops as soon as the next file won't fit.
        usage = mock.Mock(free=400_000, total=10 ** 9, used=0)
        with mock.patch.object(engine, "same_drive", return_value=False), \
                mock.patch.object(engine.shutil, "disk_usage", return_value=usage):
            s = self.run_job(mode="move")
        self.assertEqual(s["state"], "failed")
        self.assertIn("space", s["message"])
        self.assertEqual(tree(self.src), self.before)          # a move removed nothing

    def test_check_counts_files_and_bytes(self):
        info = engine.check(self.src, self.dst)
        self.assertEqual(info["files"], 4)
        self.assertEqual(info["bytes"], 2_800_010)
        self.assertFalse(info["exists"])

    def test_drive_info(self):
        d = engine.drive_info(self.dst)
        self.assertGreater(d["total"], 0)
        self.assertTrue(d["name"])

    def test_scan_reports_progress_and_matches_walk(self):
        seen = []
        files, dirs = engine.scan(self.src, lambda n, b: seen.append((n, b)))
        walked = sorted(os.path.relpath(os.path.join(r, f), self.src)
                        for r, _, fs in os.walk(self.src) for f in fs)
        self.assertEqual(sorted(f[1] for f in files), walked)
        self.assertEqual(seen[-1], (4, 2_800_010))
        self.assertTrue(dirs)

    def test_scan_can_be_cancelled(self):
        ev = threading.Event()
        ev.set()
        for i in range(30):                       # enough folders for a progress check
            os.makedirs(os.path.join(self.src, "many", str(i)))
        with mock.patch.object(engine.time, "monotonic", side_effect=[0] + [10 * i for i in range(1, 500)]):
            with self.assertRaises(engine.Cancelled):
                engine.scan(self.src, None, ev)

    def test_job_reuses_the_window_count(self):
        info = engine.check(self.src, self.dst)
        with mock.patch.object(engine, "scan", side_effect=AssertionError("counted twice")):
            job = engine.Job(self.src, self.dst, "copy", "keep", info["_listing"])
            job.run()
        self.assertEqual(job.state, "done", job.message)
        self.assertEqual(job.done_files, 4)


class AskTest(Folder):
    """ask=True: a file that keeps failing is held and the person is asked, while
    the other files carry on (big.bin is the 2.5 MB file that "keeps failing")."""

    def start_asking(self, mode="copy", broken=("big.bin",)):
        self.broken = set(broken)
        real = engine.Job._copy_one

        def flaky(job, src, dst, size):
            if os.path.basename(src) in self.broken:
                raise PermissionError(13, "locked", src)
            return real(job, src, dst, size)

        for p in (mock.patch.object(engine.Job, "_copy_one", flaky),
                  mock.patch.object(engine, "RETRIES", 1),
                  mock.patch.object(engine, "same_drive", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.job = engine.Job(self.src, self.dst, mode, "keep", ask=True)
        self.thread = threading.Thread(target=self.job.run, daemon=True)
        self.thread.start()
        return self.wait_for(lambda s: s["questions"] and s["state"] == "waiting")

    def wait_for(self, cond, limit=10):
        end = time.time() + limit
        while time.time() < end:
            s = self.job.snapshot()
            if cond(s):
                return s
            time.sleep(0.01)
        self.fail("timed out; last state: %r" % (self.job.snapshot(),))

    def finish(self):
        self.thread.join(10)
        self.assertFalse(self.thread.is_alive())
        return self.job.snapshot()

    def test_holds_the_failing_file_and_copies_the_rest(self):
        s = self.start_asking()
        self.assertEqual(len(s["questions"]), 1)
        q = s["questions"][0]
        self.assertTrue(q["name"].endswith("big.bin"))
        self.assertIn("permission", q["reason"])
        self.assertEqual(s["done_files"], 3)                 # the other three already arrived
        self.assertEqual(s["held_bytes"], 2_500_000)
        self.assertEqual(s["left"], 0)                      # nothing else to wait for but you
        self.assertTrue(os.path.isfile(os.path.join(self.dst, "Photos", "a.jpg")))

        self.broken.clear()                                 # the person closed the program...
        self.assertTrue(self.job.answer(q["id"], "retry"))  # ...and pressed Try again
        s = self.finish()
        self.assertEqual(s["state"], "done", s["message"])
        self.assertEqual(s["questions"], [])
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_skip_reports_it_and_a_move_keeps_that_original(self):
        s = self.start_asking(mode="move")
        self.assertTrue(self.job.answer(s["questions"][0]["id"], "skip"))
        s = self.finish()
        self.assertEqual(s["state"], "failed")
        self.assertIn("You chose to skip it", s["errors"][0]["error"])
        left = [f for _, _, fs in os.walk(self.src) for f in fs]
        self.assertEqual(left, ["big.bin"])                 # only the skipped original stays

    def test_answer_all(self):
        s = self.start_asking(broken=("big.bin", "b ü.bin"))
        self.assertEqual(len(s["questions"]), 2)
        self.broken.clear()
        self.assertEqual(self.job.answer_all("retry"), 2)
        self.assertEqual(self.finish()["state"], "done")

    def test_a_retry_that_fails_again_asks_again(self):
        s = self.start_asking()
        first = s["questions"][0]["id"]
        self.job.answer(first, "retry")                     # still broken
        s = self.wait_for(lambda s: s["questions"] and s["questions"][0]["id"] != first)
        self.assertEqual(len(s["questions"]), 1)
        self.job.answer(s["questions"][0]["id"], "skip")
        self.assertEqual(self.finish()["state"], "failed")

    def test_cancel_while_waiting(self):
        self.start_asking()
        self.job.cancel()
        self.assertEqual(self.finish()["state"], "cancelled")

    def test_bad_answers_are_refused(self):
        s = self.start_asking()
        self.assertFalse(self.job.answer(s["questions"][0]["id"], "delete"))
        self.assertFalse(self.job.answer(999, "skip"))
        self.job.cancel()
        self.finish()

    def test_an_original_that_cannot_be_removed_is_asked_about(self):
        real_remove = os.remove
        stuck = {"on": True}

        def remove(p, *a, **k):
            if stuck["on"] and p.endswith("a.jpg"):
                raise PermissionError(13, "in use", p)
            return real_remove(p, *a, **k)

        with mock.patch.object(engine.os, "remove", remove):
            s = self.start_asking(mode="move", broken=())
            q = s["questions"][0]
            self.assertEqual(q["kind"], "remove")
            self.assertIn("original could not be removed", q["reason"])
            stuck["on"] = False
            self.job.answer(q["id"], "retry")
            s = self.finish()
        self.assertEqual(s["state"], "done", s["message"])
        self.assertEqual([f for _, _, fs in os.walk(self.src) for f in fs], [])


class DriveTest(Folder):
    """The destination drive itself stops working (unplugged, failing)."""

    def test_refuses_a_broken_drive_before_writing(self):
        with mock.patch.object(engine, "drive_works", return_value=False):
            s = self.run_job()
        self.assertEqual(s["state"], "failed")
        self.assertIn("is not working", s["message"])
        self.assertEqual(os.listdir(self.dst), [])

    def test_drive_dies_mid_copy_asks_once_then_carries_on(self):
        dead = {"on": True}
        real = engine.Job._copy_one

        def copy(job, src, dst, size):
            if dead["on"]:
                raise OSError(22, "Invalid argument")
            return real(job, src, dst, size)

        works = iter([True])                           # fine at the start, then dead
        with mock.patch.object(engine.Job, "_copy_one", copy), \
                mock.patch.object(engine, "RETRIES", 0), \
                mock.patch.object(engine, "drive_works", lambda d: next(works, not dead["on"])):
            job = engine.Job(self.src, self.dst, "copy", ask=True)
            t = threading.Thread(target=job.run, daemon=True)
            t.start()
            end = time.time() + 10
            while time.time() < end and not job.snapshot()["questions"]:
                time.sleep(0.01)
            time.sleep(0.3)                            # give other files the chance to fail too
            qs = job.snapshot()["questions"]
            self.assertEqual([q["kind"] for q in qs], ["drive"])   # one question, not one per file
            self.assertTrue(job.answer(qs[0]["id"], "retry"))      # still dead: stays
            self.assertEqual(len(job.snapshot()["questions"]), 1)
            dead["on"] = False                                     # plugged back in
            self.assertTrue(job.answer(qs[0]["id"], "retry"))
            t.join(10)
        self.assertEqual(job.state, "done", job.message)
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_stop_on_a_dead_drive(self):
        works = iter([True])
        with mock.patch.object(engine.Job, "_copy_one", side_effect=OSError(22, "x")), \
                mock.patch.object(engine, "RETRIES", 0), \
                mock.patch.object(engine, "drive_works", lambda d: next(works, False)):
            job = engine.Job(self.src, self.dst, "copy", ask=True)
            t = threading.Thread(target=job.run, daemon=True)
            t.start()
            end = time.time() + 10
            while time.time() < end and not job.snapshot()["questions"]:
                time.sleep(0.01)
            job.answer(job.snapshot()["questions"][0]["id"], "skip")
            t.join(10)
        self.assertEqual(job.state, "cancelled")

    def test_a_move_keeps_every_original_if_the_drive_dies_before_cleanup(self):
        works = iter([True])                           # fine at the start, dead at the end
        with mock.patch.object(engine, "same_drive", return_value=False), \
                mock.patch.object(engine, "drive_works", lambda d: next(works, False)):
            s = self.run_job(mode="move")
        self.assertEqual(s["state"], "failed")
        self.assertIn("No originals were removed", s["message"])
        self.assertEqual(tree(self.src), self.before)


class StreamTest(Folder):
    def test_copying_starts_before_counting_ends(self):
        gate = threading.Event()
        real_walk = engine.walk

        def slow_walk(src, cancel=None, threads=1):
            for i, item in enumerate(real_walk(src, cancel)):
                yield item
                if item[0] == "file" and not gate.is_set():
                    yield ("tick",)                    # the first folder is handed over...
                    gate.wait(10)                      # ...then counting stalls
        with mock.patch.object(engine, "fast_walk", slow_walk):
            job = engine.Job(self.src, self.dst, "copy")
            t = threading.Thread(target=job.run, daemon=True)
            t.start()
            end = time.time() + 10
            while time.time() < end and job.snapshot()["done_files"] < 1:
                time.sleep(0.01)
            s = job.snapshot()
            self.assertEqual(s["done_files"], 1)       # one file already copied...
            self.assertTrue(s["counting"])             # ...while still counting
            gate.set()
            t.join(10)
        self.assertEqual(job.state, "done", job.message)
        self.assertFalse(job.counting)
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)


class ScannerTest(Folder):
    def test_parallel_count_matches_the_plain_walk(self):
        plain = sorted((i[1:] if i[0] == "dir" else i[2:]) for i in engine.walk(self.src) if i[0] != "tick")
        fast = sorted((i[1:] if i[0] == "dir" else i[2:]) for i in engine.fast_walk(self.src, None, 4) if i[0] != "tick")
        self.assertEqual(plain, fast)

    def test_a_folder_comes_before_what_is_inside_it(self):
        seen = set()
        for it in engine.fast_walk(self.src, None, 4):
            if it[0] == "dir":
                seen.add(it[1])
            elif it[0] == "file" and os.sep in it[2]:
                self.assertIn(os.path.dirname(it[2]), seen)

    def test_scanner_counts_and_a_job_follows_it_without_counting_again(self):
        sc = engine.Scanner(self.src, threads=4)
        calls = []
        real = engine.fast_walk
        with mock.patch.object(engine, "fast_walk", lambda *a, **k: calls.append(1) or real(*a, **k)):
            job = engine.Job(self.src, self.dst, "copy", scanner=sc)
            job.run()
        self.assertEqual(job.state, "done", job.message)
        self.assertEqual(calls, [])                    # the job did not start a second count
        self.assertEqual(job.total_files, sc.files)
        self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)


class SpeedPlanTest(unittest.TestCase):
    def plan(self, a, b, fast=True):
        kinds = {"A": a, "B": b}
        with mock.patch.object(engine, "drive_kind", lambda p: kinds[p]):
            return engine.plan_speed("A", "B", fast)

    def test_turbo_only_ssd_to_ssd(self):
        self.assertEqual(self.plan("ssd", "ssd")[0], engine.TURBO_WORKERS)
        self.assertIn("Turbo", self.plan("ssd", "ssd")[1])
        self.assertEqual(self.plan("hdd", "ssd")[0], 1)
        self.assertEqual(self.plan("ssd", "removable")[0], 1)
        self.assertEqual(self.plan("ssd", "unknown")[0], engine.SMALL_WORKERS)
        self.assertEqual(self.plan("ssd", "ssd", fast=False)[0], 1)

    def test_drive_kind_and_health_on_this_machine(self):
        here = tempfile.gettempdir()
        self.assertIn(engine.drive_kind(here), ("ssd", "hdd", "removable", "unknown"))
        self.assertTrue(engine.drive_works(here))
        self.assertFalse(engine.drive_works(os.path.join(here, "no-such-folder-bigmove")))


class FriendlyTest(unittest.TestCase):
    def test_file_in_use_is_named_as_such(self):
        class InUse(OSError):                               # how Windows error 32 arrives:
            winerror = 32                                   # errno 13, "access denied"
        self.assertIn("Another program has it open", engine.friendly(InUse(13, "cannot access")))
        self.assertIn("No permission", engine.friendly(PermissionError(13, "denied")))


class EstimateTest(unittest.TestCase):
    """The time left is always a number once any data has moved."""

    def job(self, done, total, samples, started_ago):
        j = engine.Job(".", ".")
        now = 1000.0
        j.state, j.total_bytes, j.done_bytes = "running", total, done
        j.samples.extend((now - age, b) for age, b in samples)
        j.copy_started = now - started_ago
        return j, now

    def test_none_only_before_data_moves(self):
        j, now = self.job(0, 100, [], 5)
        j.copy_started = None
        self.assertIsNone(j.estimate(now))

    def test_uses_the_last_ten_seconds(self):
        j, now = self.job(600, 1000, [(8, 200), (0, 600)], 60)   # 50 bytes/s lately
        self.assertAlmostEqual(j.estimate(now), 8.0)

    def test_falls_back_to_the_average_when_stalled(self):
        j, now = self.job(500, 1000, [(30, 400), (25, 500)], 50)  # nothing for 25 s
        self.assertAlmostEqual(j.estimate(now), 50.0)            # 10 bytes/s on average

    def test_files_on_hold_are_left_out(self):
        j, now = self.job(500, 1000, [(10, 0), (0, 500)], 10)
        j.held_bytes = 300
        self.assertAlmostEqual(j.estimate(now), 4.0)             # 200 bytes at 50/s

    def test_done_is_zero(self):
        j, now = self.job(1000, 1000, [], 10)
        j.state = "done"
        self.assertEqual(j.estimate(now), 0.0)


if __name__ == "__main__":
    unittest.main()
