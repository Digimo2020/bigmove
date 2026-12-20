/* Preview only: a fake transfer used when index.html is opened in a browser with ?demo.
   The real app never uses this; Python provides the real data. */
window.BigMoveDemo = function () {
  const GB = 1073741824;
  const names = ["DCIM/IMG_4021.MOV", "DCIM/IMG_4022.HEIC", "Projects/site/render_final.exr", "Projects/site/model.blend",
    "Music/Album/01 Opening.flac", "Backups/2026-11.sparsebundle/band.3f", "Video/raw/clip_0042.mp4", "Docs/Contract.pdf"];
  let job = null;
  const drive = (name, total, free) => ({ name, total, free, used: total - free, path: "/" });
  return {
    pick_file: async () => ({ path: "/Users/me/Movies/Holiday 2026.mov", name: "Holiday 2026.mov", is_folder: false, drive: drive("Main drive", 494 * GB, 252 * GB) }),
    pick_folder: async () => job === null && !window.__pickedSrc
      ? (window.__pickedSrc = true, { path: "/Users/me/Pictures/Photo Library", name: "Photo Library", is_folder: true, drive: drive("Main drive", 494 * GB, 252 * GB) })
      : { path: "/Volumes/Backup 2TB/Archive", name: "Archive", is_folder: true, drive: drive("Backup 2TB", 1863 * GB, 904 * GB) },
    // Counting that takes a few seconds, like a big folder (?count=NN sets the seconds)
    precheck: async () => ({ same_drive: false, free: 904 * GB, exists: false, is_folder: true, target: "/Volumes/Backup 2TB/Archive/Photo Library" }),
    check_start: async () => { window.__countT0 = Date.now(); return true; },
    check_status: async () => {
      const secs = +(new URLSearchParams(location.search).get("count") || 7), t = (Date.now() - window.__countT0) / 1000, f = Math.min(1, t / secs);
      const info = { files: 106054, bytes: 88.1 * GB, is_folder: true, exists: false, same_drive: false, free: 904 * GB, target: "/Volumes/Backup 2TB/Archive/Photo Library" };
      return { done: f >= 1, files: Math.round(info.files * f), bytes: info.bytes * f, seconds: t, info: f >= 1 ? info : null };
    },
    open_link: async (n) => { console.log("open", n); return true; },
    check: async () => { await new Promise((r) => setTimeout(r, 500)); return { files: 1284, bytes: 48.6 * GB, is_folder: true, exists: false, same_drive: false, free: 904 * GB, target: "/Volumes/Backup 2TB/Archive/Photo Library" }; },
    start: async (s, d, mode) => {
      job = { t0: Date.now(), done: 0, files: 0, total: 48.6 * GB, n: 1284, recent: [], mode, cancel: false, cur: 0, curSize: 1, curDone: 0, state: "running", last: Date.now(), speed: 0, questions: [], asked: 0 };
      return true;
    },
    // Two files that "keep failing", to show how BigMove asks while it keeps going
    answer: async (id, choice) => { const q = job && job.questions.find((x) => x.id === id); if (q) { q.answer = choice; setTimeout(() => { job.questions = job.questions.filter((x) => x !== q); }, 700); } return !!q; },
    answer_all: async (choice) => { if (!job) return 0; const n = job.questions.length; job.questions.forEach((q) => { q.answer = choice; }); setTimeout(() => { job.questions = []; }, 700); return n; },
    hide_to_tray: async () => true,
    tray_available: async () => true,
    finish: () => { if (job) { job.t0 -= 41000; job.done = job.total - 1; job.curSize = 1; job.curDone = 0; } },
    cancel: async () => { if (job) job.cancel = true; },
    drive: async () => drive("Backup 2TB", 1863 * GB, 860 * GB),
    reveal: async () => {},
    version: async () => "demo",
    status: async () => {
      if (!job) return null;
      const now = Date.now(), dt = (now - job.last) / 1000; job.last = now;
      if (job.state === "running") {
        const t = (now - job.t0) / 1000;
        job.speed = (180 + 90 * Math.sin(t / 2.3) + 40 * Math.sin(t * 1.7) + Math.random() * 30) * 1048576 * 6;
        let add = job.speed * dt;
        while (add > 0 && job.done < job.total) {
          const room = job.curSize - job.curDone, step = Math.min(room, add);
          job.curDone += step; job.done += step; add -= step;
          if (job.curDone >= job.curSize) {
            if (job.curSize > 1) { job.files++; job.recent.push({ name: names[job.files % names.length].replace(/(\d+)/, (m) => String(+m + job.files)), size: job.curSize, status: job.files % 97 === 0 ? "skipped" : "copied" }); }
            job.curSize = (Math.random() < .2 ? 0.6 + Math.random() * 2 : Math.random() * .08) * GB; job.curDone = 0;
            job.cur = names[(job.files + 1) % names.length];
          }
        }
        if (job.files >= 6 && job.asked === 0) { job.asked = 1; job.questions.push({ id: 1, name: "Docs/Contract.pdf", reason: "Another program has it open. Close that program and try again.", kind: "copy" }); }
        if (job.files >= 9 && job.asked === 1) { job.asked = 2; job.questions.push({ id: 2, name: "Video/raw/clip_0099.mp4", reason: "The drive reported a read/write error.", kind: "copy" }); }
        if (job.done >= job.total) { job.done = job.total; job.files = job.n; job.state = "done"; }
        if (job.cancel) job.state = "cancelled";
      }
      const elapsed = (now - job.t0) / 1000;
      return { state: job.state, message: job.state === "cancelled" ? "Nothing half-copied was left behind, and the originals are untouched." : "", mode: job.mode, instant: false,
        total_bytes: job.total, done_bytes: job.done, total_files: job.n, done_files: job.files, skipped: Math.floor(job.files / 97),
        current: job.cur, current_size: job.curSize, current_done: job.curDone, speed: job.state === "running" ? job.speed : 0, elapsed,
        left: job.speed ? (job.total - job.done) / job.speed : null, recent: job.recent.slice(-12), errors: [], error_count: 0,
        questions: job.questions.map((q) => ({ ...q })), held_bytes: 0,
        // the first seconds: copying already runs while the files are still being counted
        counting: job.state === "running" && elapsed < 8,
        speed_note: /one/.test(location.search) ? "One file at a time (best for a spinning hard drive)" : "Turbo: 4 small files at a time (SSD to SSD)",
        workers: /one/.test(location.search) ? 1 : 4 };
    },
  };
};

/* Screenshot helper: index.html?demo&shot=setup|run|done&theme=light|dark sets the scene by itself. */
window.addEventListener("load", () => {
  const q = new URLSearchParams(location.search), shot = q.get("shot");
  if (!shot) return;
  const $ = (id) => document.getElementById(id), wait = (ms) => new Promise((r) => setTimeout(r, ms));
  if (q.get("theme")) document.documentElement.dataset.theme = q.get("theme");
  const st = document.createElement("style");
  st.textContent = "*,*::before,*::after{animation-duration:.001ms!important;animation-delay:0s!important}";
  document.head.appendChild(st);
  (async () => {
    await wait(200); $("pickSrcFolder").click();
    await wait(200); $("pickDst").click();
    await wait(900);
    if (shot === "setup") return;
    $("startBtn").click();
    if (shot === "done") { await wait(3000); window.__demoApi.finish(); }
    else await wait(600);
  })();
});
