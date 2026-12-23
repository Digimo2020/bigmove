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


class EngineTest(unittest.TestCase):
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

    def test_read_ahead_copy_is_identical(self):
        with mock.patch.object(engine, "NATIVE", None):
            for chunk in (1000, 2_500_000 - 1, 1_250_000):     # many pieces, one byte over, exact fit
                with self.subTest(chunk=chunk), mock.patch.object(engine, "CHUNK", chunk):
                    s = self.run_job(clash="replace")
                    self.assertEqual(s["state"], "done", s["message"])
                    self.assertEqual(s["done_bytes"], 2_800_010)
                    self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_read_ahead_stops_cleanly_when_a_drive_fails(self):
        big = os.path.join(self.src, "sub", "deep", "big.bin")
        real_open = open

        class Broken:
            """A drive that fails after a few pieces."""
            def __init__(self, f):
                self.f, self.calls = f, 0

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def fileno(self):
                return self.f.fileno()

            def _step(self, name, buf):
                self.calls += 1
                if self.calls > 3:
                    raise IOError("drive unplugged")
                return getattr(self.f, name)(buf)

            def readinto(self, buf):
                return self._step("readinto", buf)

            def write(self, buf):
                return self._step("write", buf)

        for failing in ("rb", "wb"):
            def fake_open(path, mode="r", **kw):
                f = real_open(path, mode, **kw)
                return Broken(f) if mode == failing else f

            with self.subTest(failing=failing), \
                    mock.patch.object(engine, "CHUNK", 1000), mock.patch.object(engine, "RETRIES", 0), \
                    mock.patch.object(engine, "NATIVE", None), mock.patch.object(engine, "same_drive", return_value=False), \
                    mock.patch.object(engine, "open", fake_open, create=True):
                threads = threading.active_count()
                job = engine.Job(big, self.dst, "move")
                job.run()
                self.assertEqual(job.state, "failed")
                self.assertEqual(job.done_bytes, 0)
                self.assertTrue(os.path.exists(big))            # the original stays
                self.assertEqual(os.listdir(self.dst), [])      # no half file
                self.assertEqual(threading.active_count(), threads)

    def test_helpers_only_when_both_drives_are_solid_state(self):
        real = engine.ThreadPoolExecutor
        for src_ssd, dst_ssd, expected in ((True, True, engine.SMALL_WORKERS), (True, False, 1), (False, True, 1)):
            with self.subTest(src=src_ssd, dst=dst_ssd), \
                    mock.patch.object(engine, "is_fast_drive", return_value=False), \
                    mock.patch.object(engine, "is_solid_state",
                                      side_effect=lambda p: src_ssd if p == self.src else dst_ssd), \
                    mock.patch.object(engine, "ThreadPoolExecutor", side_effect=real) as pool:
                s = self.run_job(clash="replace")
                self.assertEqual(s["state"], "done", s["message"])
                pool.assert_called_once_with(max_workers=expected)
                self.assertEqual(tree(os.path.join(self.dst, "Photos")), self.before)

    def test_refuses_bad_destinations(self):
        self.assertIn("error", engine.check(self.src, os.path.join(self.src, "sub")))      # into itself
        self.assertIn("error", engine.check(self.src, os.path.dirname(self.src)))           # already there
        self.assertIn("error", engine.check(os.path.join(self.src, "nope"), self.dst))      # missing
        self.assertIn("error", engine.check(self.src, os.path.join(self.dst, "nope")))

    def test_refuses_when_drive_is_full(self):
        usage = mock.Mock(free=10, total=100, used=90)
        with mock.patch.object(engine, "same_drive", return_value=False), \
                mock.patch.object(engine.shutil, "disk_usage", return_value=usage):
            s = self.run_job()
        self.assertEqual(s["state"], "failed")
        self.assertIn("space", s["message"])
        self.assertEqual(os.listdir(self.dst), [])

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


if __name__ == "__main__":
    unittest.main()
