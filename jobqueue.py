"""A line of copy / move jobs: each one starts by itself when the one before has finished.

Pure logic, no window and no disk work of its own, so it can be tested with pretend jobs.
A job is anything with run(), cancel(), snapshot() and a state that ends in
"done", "cancelled" or "failed" (engine.Job is one).
"""
import os
import threading

TERMINAL = ("done", "cancelled", "failed")


class JobQueue:
    def __init__(self, make_job):
        self._make = make_job                 # make_job(item) -> job
        self._lock = threading.Lock()
        self._waiting = []                    # items not started yet
        self._current = None                  # {"id", "item", "job", "recorded"}
        self._finished = []                   # summaries of the jobs that ended in this run
        self._next_id = 1
        self._active = False                  # a worker thread is going through the line

    # ---------- changing the line ----------
    def busy(self):
        with self._lock:
            return self._active

    def add(self, item):
        """Put a job at the end of the line. If nothing is running it starts right away.
        item: {"src", "dst", "mode", "clash", "meta": {...}, optional "listing"}.
        Returns (id, started_now)."""
        item = dict(item)
        with self._lock:
            item["id"] = self._next_id
            self._next_id += 1
            if self._active:
                item.pop("listing", None)     # an old file list may be out of date by then
                self._waiting.append(item)
                return item["id"], False
            self._finished = []               # a new run begins
            self._current = self._promote(item)
            self._active = True
        threading.Thread(target=self._work, daemon=True).start()
        return item["id"], True

    def remove(self, job_id):
        """Take one waiting job out of the line. The running job cannot be removed here."""
        with self._lock:
            for i, it in enumerate(self._waiting):
                if it["id"] == job_id:
                    del self._waiting[i]
                    return True
        return False

    def clear(self):
        """Drop every waiting job. Returns how many were dropped."""
        with self._lock:
            n = len(self._waiting)
            self._waiting = []
            return n

    def cancel(self):
        """Stop the running job. The line then goes on with the next one."""
        with self._lock:
            cur = self._current
        if cur and self._active:
            cur["job"].cancel()

    # ---------- the worker ----------
    def _promote(self, item):
        return {"id": item["id"], "item": item, "job": self._make(item), "recorded": False}

    def _work(self):
        while True:
            with self._lock:
                cur = self._current
            cur["job"].run()
            with self._lock:
                self._finished.append(self._summary(cur))
                cur["recorded"] = True
                if self._waiting:
                    self._current = self._promote(self._waiting.pop(0))
                else:
                    self._active = False
                    return

    # ---------- what the window shows ----------
    @staticmethod
    def _name(item):
        meta = item.get("meta") or {}
        return meta.get("name") or os.path.basename(str(item.get("src", "")).rstrip("\\/")) or "item"

    def _summary(self, cur):
        s = cur["job"].snapshot()
        item = cur["item"]
        return {"id": cur["id"], "name": self._name(item), "mode": item.get("mode"),
                "state": s["state"], "message": s.get("message", ""),
                "files": max(0, s["done_files"] - s["skipped"] - s["error_count"]),
                "skipped": s["skipped"], "failed": s["error_count"],
                "bytes": s["done_bytes"], "elapsed": s["elapsed"],
                "dst": item.get("dst")}

    def _batch(self):
        rows = list(self._finished)
        cur = self._current
        if cur and not cur["recorded"] and cur["job"].state in TERMINAL:
            rows.append(self._summary(cur))
        return {
            "jobs": len(rows),
            "ok": sum(1 for r in rows if r["state"] == "done" and not r["failed"]),
            "stopped": sum(1 for r in rows if r["state"] == "cancelled"),
            "problems": sum(1 for r in rows if r["state"] == "failed" or (r["state"] == "done" and r["failed"])),
            "bytes": sum(r["bytes"] for r in rows),
            "files": sum(r["files"] for r in rows),
            "elapsed": sum(r["elapsed"] for r in rows),
            "last_dst": rows[-1]["dst"] if rows else None,
            "rows": rows,
        }

    def status(self):
        """The running job's progress plus the line. None if nothing ever ran."""
        with self._lock:
            cur = self._current
            if cur is None:
                return None
            snap = cur["job"].snapshot()
            snap["job_id"] = cur["id"]
            snap["meta"] = cur["item"].get("meta") or {}
            snap["queue"] = [{"id": it["id"], "name": self._name(it), "mode": it.get("mode"),
                              "meta": it.get("meta") or {}} for it in self._waiting]
            snap["more"] = bool(self._waiting)
            snap["batch"] = self._batch()
            return snap
