/* Preview only: a fake transfer used when index.html is opened in a browser with ?demo.
   The real app never uses this; Python provides the real data. */
window.BigMoveDemo = function () {
  const GB = 1073741824;
  const names = ["DCIM/IMG_4021.MOV", "DCIM/IMG_4022.HEIC", "Projects/site/render_final.exr", "Projects/site/model.blend",
    "Music/Album/01 Opening.flac", "Backups/2026-11.sparsebundle/band.3f", "Video/raw/clip_0042.mp4", "Docs/Contract.pdf"];
  let job = null, nextId = 1, waiting = [], finished = [];
  const mkJob = (mode, meta) => ({ id: nextId++, meta, t0: Date.now(), done: 0, files: 0, total: (meta.bytes || 48.6 * GB), n: meta.files || 1284, recent: [], mode, cancel: false, cur: 0, curSize: 1, curDone: 0, state: "running", last: Date.now(), speed: 0 });
  const ended = (j) => ["done", "cancelled", "failed"].includes(j.state);
  const drive = (name, total, free) => ({ name, total, free, used: total - free, path: "/" });
  return {
    pick_file: async () => ({ path: "/Users/me/Movies/Holiday 2026.mov", name: "Holiday 2026.mov", is_folder: false, drive: drive("Main drive", 494 * GB, 252 * GB) }),
    pick_folder: async () => job === null && !window.__pickedSrc
      ? (window.__pickedSrc = true, { path: "/Users/me/Pictures/Photo Library", name: "Photo Library", is_folder: true, drive: drive("Main drive", 494 * GB, 252 * GB) })
      : { path: "/Volumes/Backup 2TB/Archive", name: "Archive", is_folder: true, drive: drive("Backup 2TB", 1863 * GB, 904 * GB) },
    check: async () => { await new Promise((r) => setTimeout(r, 500)); return { files: 1284, bytes: 48.6 * GB, is_folder: true, exists: false, same_drive: false, free: 904 * GB, target: "/Volumes/Backup 2TB/Archive/Photo Library" }; },
    start: async (s, d, mode, clash, meta) => {
      finished = []; waiting = [];
      job = mkJob(mode, meta || {});
      return true;
    },
    queue_add: async (s, d, mode, clash, meta) => {
      if (!job || (ended(job) && !waiting.length)) { finished = []; job = mkJob(mode, meta || {}); return { id: job.id, started: true }; }
      const it = { id: nextId++, name: (meta || {}).name, mode, meta: meta || {} };
      waiting.push(it);
      return { id: it.id, started: false };
    },
    queue_remove: async (id) => { const n = waiting.length; waiting = waiting.filter((w) => w.id !== id); return waiting.length < n; },
    queue_clear: async () => { const n = waiting.length; waiting = []; return n; },
    finish: () => { if (job) { job.t0 -= 41000; job.done = job.total - 1; job.curSize = 1; job.curDone = 0; } },
    cancel: async () => { if (job) job.cancel = true; },
    drive: async () => drive("Backup 2TB", 1863 * GB, 860 * GB),
    reveal: async () => {},
    version: async () => "demo",
    set_capture_notes: async (on) => on,
    language: async (c) => (c || "en").startsWith("pt") ? "pt" : "en",
    set_language: async (c) => c,
    image_open_dialog: async () => demoPicture(),
    image_open: async () => demoPicture(),
    image_paste: async () => demoPicture(true),
    image_estimate: async (o) => {
      const c = o.crop, w0 = c ? c[2] - c[0] : 4000, h0 = c ? c[3] - c[1] : 2667;
      let w = w0, h = h0;
      if (o.resize && o.resize.mode === "percent") { w = Math.round(w0 * o.resize.percent / 100); h = Math.round(h0 * o.resize.percent / 100); }
      if (o.resize && o.resize.mode === "size") { w = o.resize.w || w0; h = o.resize.h || h0; }
      const k = w * h * (o.format === "png" ? 1.4 : o.format === "webp" ? .05 * o.quality / 90 : .09 * o.quality / 90);
      return { width: w, height: h, bytes: k, bytes_text: k > 1048576 ? (k / 1048576).toFixed(1) + " MB" : Math.round(k / 1024) + " KB" };
    },
    image_save: async (o) => ({ path: "C:/Users/me/Pictures/holiday-edited." + o.format, name: "holiday-edited." + o.format, width: 1000, height: 667, bytes_text: "212 KB", next_to_original: true }),
    image_copy: async () => ({ ok: true, width: 1000, height: 667 }),
    image_reveal: async () => {},
    pdf_open_dialog: async () => demoPdf(),
    pdf_open: async () => demoPdf(),
    pdf_page: async (i, w) => demoPdfPage(i),
    pdf_logo: async () => ({ id: "s" + Date.now(), ratio: 3, preview: "data:image/svg+xml," + encodeURIComponent("<svg xmlns='http://www.w3.org/2000/svg' width='300' height='100'><rect width='300' height='100' rx='16' fill='#097b6d'/><circle cx='50' cy='50' r='24' fill='#fff'/><rect x='92' y='38' width='170' height='24' rx='12' fill='#fff'/></svg>") }),
    pdf_sign: async (url) => ({ id: "s" + Date.now(), ratio: 960 / 360, preview: url }),
    pdf_save: async (o) => { await new Promise((r) => setTimeout(r, 300)); return { original: o.what === "save", path: "C:/Users/me/Documents/offer-edited.pdf", name: o.what === "split" ? "offer-pages" : o.what === "extract" ? "offer-extract.pdf" : "offer-edited.pdf", count: o.pages.length, before_text: "18.4 MB", after_text: "3.1 MB" }; },
    pdf_fields: async (i) => i ? [] : DEMO_FORM.map(([name, kind, y], n) => ({ name, tip: "", kind, value: "", lines: false, max: 0, on: "/Yes",
      box: kind === "check" ? [60 / 595, y / 842, 16 / 595, 16 / 842] : [200 / 595, y / 842, 335 / 595, 22 / 842] })),
    pdf_line: async (i, x, y) => Math.abs(y - 100 / 842) < 0.03 ? { text: "Registration", x: 60 / 595, y: 108 / 842, size: 26, box: [60 / 595, 84 / 842, 145 / 595, 30 / 842], at: [0.2, 100 / 842], color: "#1f2937", font: "sans", bold: true, italic: false } : null,
    pdf_take_out: async (spots) => { window.__noTitle = spots.length > 0; return null; },
    stash_load: async () => window.__stash || (window.__stash = { current: 0, starters: ["Name", "Phone", "Email"], profiles: [["Personal", "Ana Exemplo", "ana@example.com"], ["Studio", "Exemplo Lda", "studio@example.com"], ["Rui", "Rui Exemplo", "rui@example.com"]].map(([name, full, mail]) => ({ name, items: [["Name", full], ["Birthday", "01/01/1990"], ["Phone", "+000 000 000 000"], ["Email", mail], ["Address", "Rua do Exemplo 1\nLisboa"], ["Company", "Exemplo Lda"], ["Website", "www.example.com"], ["Blog", "blog.example.com"]].map(([label, value]) => ({ label, value })) })) }),
    stash_save: async () => ({}),
    account_state: async () => null,
    pulse_computer: async () => ({ groups: [{ title: "Computer", rows: [["Model", "ASUS · PRIME Z690-P"], ["System", "Windows 11 Pro · 26100"]] }, { title: "Hardware", rows: [["Processor", "Intel Core i7-12700K · 12 cores"], ["Memory", "32 GB · 5200 MHz · 2 of 4 slots"], ["Graphics", "NVIDIA GeForce RTX 3070"]] }, { title: "Drivers", rows: [["Problem", "Unknown device"]] }], links: ["Update", "Windows 11", "ASUS", "NVIDIA", "Intel"] }),
    pulse_drives: async () => [{ name: "C:", path: "C:/", total: 1e12, free: 3e11, used: 7e11, model: "Samsung SSD 980", kind: "SSD", health: "good", wear: 6, temperature: 38, hours: 1317, errors: 0 }, { name: "D:", path: "D:/", total: 2e12, free: 1e11, used: 1.9e12, model: "WDC WD20EZRZ", kind: "Hard drive", health: "bad", wear: null, temperature: 44, hours: 41200, errors: 12 }],
    pulse_speed: async () => ({ write: 4.3e8, read: 1.1e9 }),
    pdf_sample: async () => ({ ...demoPdf(), name: "Sample form.pdf", sample: true }),
    pdf_restore: async () => null,
    copy_text: async () => null,
    batch_pick: async (sub) => demoFolder(sub),
    batch_folder: async (path, sub) => demoFolder(sub),
    batch_start: async (folder, o) => {
      const total = 148;
      window.__batch = { t0: Date.now(), total, o, cancel: false, freeze: null };
      return { ok: true, total, other: 6, out_folder: "C:\\Users\\me\\Pictures\\Holiday-converted" };
    },
    batch_status: async () => {
      const b = window.__batch;
      if (!b) return { state: "idle" };
      let done = b.freeze !== null ? b.freeze : Math.min(b.total, Math.floor((Date.now() - b.t0) / 60));
      if (b.cancel) done = Math.min(done, b.stopAt || done), b.stopAt = done;
      const failed = done >= 60 ? 2 : 0, ok = done - failed;
      const st = { total: b.total, done, ok, failed, other: 6, current: done < b.total ? "Wedding/Day 2/IMG_" + (4100 + done) + ".HEIC.jpg" : "", out_folder: "C:\\Users\\me\\Pictures\\Holiday-converted",
        bytes_in: ok * 4.1 * 1048576, bytes_out: ok * 0.9 * 1048576, elapsed: done * 0.06,
        problems: failed ? [{ name: "Wedding/Day 1/IMG_4161.jpg", error: "This is not a picture Pillow can read." }, { name: "scans/old.tif", error: "image file is truncated (12 bytes not processed)" }] : [], problems_more: 0 };
      st.bytes_in_text = (st.bytes_in / 1048576 / 1024).toFixed(2) + " GB"; st.bytes_out_text = Math.round(st.bytes_out / 1048576) + " MB"; st.elapsed_text = Math.round(st.elapsed) + " s";
      st.state = b.cancel ? "cancelled" : done >= b.total ? "done" : "running";
      st.percent = Math.floor(100 * done / b.total);
      return st;
    },
    batch_cancel: async () => { if (window.__batch) window.__batch.cancel = true; },
    batch_reveal: async () => {},
    capture_info: async () => {
      const shade = (h) => "data:image/svg+xml," + encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='320' height='200'><rect width='320' height='200' fill='hsl(${h},35%,92%)'/><rect x='18' y='18' width='120' height='12' rx='6' fill='hsl(${h},40%,70%)'/><rect x='18' y='44' width='284' height='120' rx='10' fill='hsl(${h},45%,82%)'/></svg>`);
      const recent = window.__demoShots || (window.__demoShots = [170, 210, 30, 280, 120].map((h, i) => ({ path: `C:/Users/me/Pictures/Digimo Toolbox Captures/Capture 2026-12-22 1${4 - Math.floor(i / 2)}-${String(50 - i * 7).padStart(2, "0")}-0${i}.png`, name: `Capture 2026-12-22 1${4 - Math.floor(i / 2)}-${String(50 - i * 7).padStart(2, "0")}-0${i}.png`, thumb: shade(h) })));
      return { folder: "C:\\Users\\me\\Pictures\\Digimo Toolbox Captures", clipboard: true, notes: true, notesOk: true, startup: true, area: true, recent };
    },
    capture_now: async (kind) => {
      await new Promise((r) => setTimeout(r, 400));
      const name = "Capture 2026-12-22 15-02-11.png";
      window.__demoShots.unshift({ path: "C:/demo/" + name, name, thumb: window.__demoShots[0].thumb });
      return { path: "C:/demo/" + name, width: kind === "area" ? 944 : 1920, height: kind === "area" ? 587 : 1080, copied: true, error: null, cancelled: false };
    },
    color_info: async () => ({ copy: true, area: true, saved: window.__demoSaved || (window.__demoSaved = ["#0B8F7F", "#FFB703", "#8E44AD"]), recent: window.__demoRecent || (window.__demoRecent = ["#0B8F7F", "#2FD3BC", "#EF476F", "#118AB2"]) }),
    color_describe: async (text) => {
      const m = /^#?([0-9a-f]{6})$/i.exec(String(text).trim());
      if (!m) return null;
      const n = parseInt(m[1], 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255, hex = "#" + m[1].toUpperCase();
      const hx = (h) => "#" + [h[0], h[1], h[2]].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("").toUpperCase();
      const rot = [[g, b, r], [b, r, g]];
      return { hex, rgb: [r, g, b], name: "Teal", name_exact: false, text_color: (r * 299 + g * 587 + b * 114) / 1000 > 140 ? "#000000" : "#FFFFFF",
        contrast_white: 3.9, contrast_black: 5.4,
        formats: [{ label: "HEX", value: hex }, { label: "RGB", value: `rgb(${r}, ${g}, ${b})` }, { label: "HSL", value: "hsl(173, 86%, 31%)" }, { label: "HSV", value: "hsv(173, 92%, 56%)" }, { label: "CMYK", value: "cmyk(92%, 0%, 11%, 44%)" }],
        matches: { complementary: [hex, hx([255 - r, 255 - g, 255 - b])], analogous: [hx(rot[0]), hex, hx(rot[1])], triadic: [hex, hx(rot[0]), hx(rot[1])], split: [hex, hx([b, g, r]), hx([g, r, b])],
          shades: [0.45, 0.3, 0.15, 0, -0.15, -0.3, -0.45].map((k) => hx([r, g, b].map((v) => k >= 0 ? v + (255 - v) * k : v * (1 + k)))) } };
    },
    color_pick: async () => { await new Promise((r) => setTimeout(r, 300)); const d = await window.__demoApi.color_describe("#EF476F"); d.copied = true; window.__demoRecent.unshift(d.hex); return d; },
    color_save: async (hex, on) => { window.__demoSaved = window.__demoSaved.filter((c) => c !== hex); if (on) window.__demoSaved.unshift(hex); return window.__demoSaved; },
    color_clear_recent: async () => (window.__demoRecent = []), color_copy_text: async () => null, set_color_copy: async (on) => on,
    capture_open_folder: async () => {}, capture_pick_folder: async () => null, open_file: async () => {},
    set_capture_clipboard: async (on) => on, set_startup: async (on) => on,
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
        if (job.done >= job.total) { job.done = job.total; job.files = job.n; job.state = "done"; }
        if (job.cancel) job.state = "cancelled";
      }
      const elapsed = (now - job.t0) / 1000;
      const row = (j) => ({ id: j.id, name: j.meta.name, mode: j.mode, state: j.state, files: j.files, skipped: 0, failed: 0, bytes: j.done, elapsed: (Date.now() - j.t0) / 1000, dst: j.meta.dst_path });
      if (ended(job) && waiting.length) {                    // the next one in line takes over
        finished.push(row(job));
        const it = waiting.shift();
        job = mkJob(it.mode, it.meta);
      }
      const rows = finished.concat(ended(job) ? [row(job)] : []);
      const batch = { jobs: rows.length, ok: rows.filter((r) => r.state === "done").length, stopped: rows.filter((r) => r.state === "cancelled").length, problems: 0,
        bytes: rows.reduce((a, r) => a + r.bytes, 0), files: rows.reduce((a, r) => a + r.files, 0), elapsed: rows.reduce((a, r) => a + r.elapsed, 0), last_dst: rows.length ? rows[rows.length - 1].dst : null, rows };
      return { job_id: job.id, meta: job.meta, more: waiting.length > 0, batch, queue: waiting.map((w) => ({ id: w.id, name: w.name, mode: w.mode, meta: w.meta })),
        state: job.state, message: job.state === "cancelled" ? "Nothing half-copied was left behind, and the originals are untouched." : "", mode: job.mode, instant: false,
        total_bytes: job.total, done_bytes: job.done, total_files: job.n, done_files: job.files, skipped: Math.floor(job.files / 97),
        current: job.cur, current_size: job.curSize, current_done: job.curDone, speed: job.state === "running" ? job.speed : 0, elapsed,
        left: job.speed ? (job.total - job.done) / job.speed : null, recent: job.recent.slice(-12), errors: [], error_count: 0 };
    },
  };
};


/* A pretend photo for the Image tool preview. */
function demoFolder(sub) {
  const on = sub !== false;
  return { path: "C:\\Users\\me\\Pictures\\Holiday", name: "Holiday", pictures: on ? 148 : 42, other: on ? 6 : 1, folders: on ? 7 : 0, bytes: on ? 612 * 1048576 : 190 * 1048576, bytes_text: on ? "612 MB" : "190 MB" };
}
function demoPicture(pasted) {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='1200' height='800'><defs><linearGradient id='s' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='#3b7bd8'/><stop offset='1' stop-color='#f6c27a'/></linearGradient></defs><rect width='1200' height='800' fill='url(#s)'/><circle cx='880' cy='250' r='80' fill='#fff4c9'/><path d='M0 560 L260 340 L470 520 L700 290 L1000 560 L1200 430 L1200 800 L0 800Z' fill='#2e4a66'/><path d='M0 650 Q300 560 600 650 T1200 620 L1200 800 L0 800Z' fill='#1f6d5e'/></svg>`;
  return { name: pasted ? "Pasted image 2026-12-22 15-04-11" : "holiday.jpg", width: 4000, height: 2667, format: pasted ? "PNG" : "JPEG", bytes: 3355443, bytes_text: "3.2 MB", has_alpha: false, path: pasted ? null : "C:/Users/me/Pictures/holiday.jpg", pasted: !!pasted, preview: "data:image/svg+xml," + encodeURIComponent(svg) };
}

function demoPdf() {
  return { name: "offer.pdf", path: "C:/Users/me/Documents/offer.pdf", signed: false, form: true, bytes_text: "18.4 MB", pages: Array.from({ length: 12 }, (_, i) => i === 3 ? { w: 842, h: 595 } : { w: 595, h: 842 }) };
}
const DEMO_FORM = [["Full name", "text", 150], ["Phone", "text", 186], ["Email", "text", 222], ["Address", "text", 258], ["Company", "text", 294], ["I agree", "check", 334]];
function demoPdfPage(i) {
  if (!i) {
    const t = (x, y, text, more = "") => `<text x='${x}' y='${y}' font-family='Helvetica,Arial' font-size='12' fill='#1f2937' ${more}>${text}</text>`;
    const rows = DEMO_FORM.map(([name, kind, y]) => t(kind === "check" ? 86 : 60, y + 14, kind === "check" ? "I agree to the terms" : name)).join("");
    const body = ["Please fill in all boxes and sign at the bottom.", "The offer is valid for 30 days from the date of this form.", "Questions? Write to us and we will answer within two days."].map((l, n) => t(60, 420 + n * 24, l)).join("");
    return "data:image/svg+xml," + encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='595' height='842'><rect width='595' height='842' fill='#fff'/>${window.__noTitle ? "" : t(60, 108, "Registration", "style='font-size:26px;font-weight:bold'")}${rows}${body}</svg>`);
  }
  const [w, h] = i === 3 ? [842, 595] : [595, 842];
  const lines = Array.from({ length: Math.floor((h - 380) / 26) }, (_, n) => `<rect x='60' y='${320 + n * 26}' width='${(w - 120) * (n % 5 === 4 ? .6 : 1)}' height='9' rx='4' fill='#d5dae1'/>`).join("");
  return "data:image/svg+xml," + encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}'><rect width='${w}' height='${h}' fill='#fff'/><rect x='60' y='90' width='240' height='22' rx='6' fill='#39424e'/><rect x='60' y='140' width='${w - 120}' height='150' rx='8' fill='hsl(${i * 47},35%,80%)'/>${lines}</svg>`);
}

/* Screenshot helper: index.html?demo&shot=setup|run|done&theme=light|dark sets the scene by itself. */
window.addEventListener("load", () => {
  const q = new URLSearchParams(location.search), shot = q.get("shot");
  if (!shot) return;
  const $ = (id) => document.getElementById(id), wait = (ms) => new Promise((r) => setTimeout(r, ms));
  if (q.get("theme")) document.documentElement.dataset.theme = q.get("theme");
  // A still picture can't show motion, so animations are switched off and a few packets are placed by hand.
  const st = document.createElement("style");
  st.textContent = "*,*::before,*::after{animation-duration:.001ms!important;animation-delay:0s!important}";
  document.head.appendChild(st);
  const packets = () => [[18, -6, 0], [41, 7, 1], [63, -3, 0], [84, 5, 1]].forEach(([x, y, small]) => {
    const p = document.createElement("div");
    p.className = "packet";
    p.style.cssText = `animation:none!important;left:${x}%;transform:translateY(${y}px) scale(${small ? .7 : 1})`;
    $("lane").appendChild(p);
  });
  (async () => {
    const tab = document.querySelector(`.tab[data-tool="${q.get("tool") || "move"}"]`);
    if (tab) tab.click();
    if (shot === "batch") {                          // the whole-folder convert
      await wait(300);
      document.querySelector('#imgMode [data-mode="folder"]').click();
      const step = q.get("step") || "empty";
      if (step === "empty") return;
      $("batchPick").click(); await wait(400);
      if (q.get("fmt")) document.querySelector('#bFmt [data-f="' + q.get("fmt") + '"]').click();
      if (q.get("size") === "fit") document.querySelector('#bSizeMode [data-m="fit"]').click();
      if (step === "ready") return;
      $("batchGo").click(); await wait(300);
      if (step === "run") { window.__batch.freeze = 71; await wait(600); return; }
      if (step === "done") { window.__batch.freeze = 148; await wait(700); return; }
      if (step === "stopped") { window.__batch.freeze = 83; await wait(500); $("bCancel").click(); await wait(800); return; }
      return;
    }
    if (shot === "pdf") {
      const $ = (id) => document.getElementById(id);
      await wait(300);
      if (q.get("open")) { $("pdfOpen").click(); await wait(500); }
      if (q.get("logo")) { $("pdfLogo").click(); await wait(200); }
      if (q.get("tick")) q.get("tick").split(",").forEach((n) => document.querySelector(`.thumb[data-i="${n}"] input`).click());
      if (q.get("fill")) { $("pdfFill").click(); await wait(300); }
      const at = (x, y, type, el) => { const b = $("pdfPage").getBoundingClientRect(); el.dispatchEvent(new PointerEvent(type, { bubbles: true, button: 0, clientX: b.left + x * b.width, clientY: b.top + y * b.height })); };
      if (q.get("zoom")) { for (let n = 0; n < +q.get("zoom"); n++) $("pdfZoomIn").click(); await wait(200); }
      if (q.get("pen")) { document.querySelector('[data-mode="pen"]').click(); at(.62, .3, "pointerdown", $("pdfPrev")); for (let n = 0; n <= 40; n++) at(.62 + .13 * (1 - Math.cos(n / 6)), .3 - .06 * Math.sin(n / 6), "pointermove", window); at(.62, .3, "pointerup", window); await wait(100); }
      if (q.get("mark")) { document.querySelector('[data-mode="mark"]').click(); at(.1, .512, "pointerdown", $("pdfPrev")); at(.72, .532, "pointermove", window); at(.72, .532, "pointerup", window); await wait(200); }
      if (q.get("edit")) { document.querySelector('[data-mode="edit"]').click(); at(.2, .119, "pointerdown", $("pdfPrev")); await wait(500); }
      if (q.get("text")) { document.querySelector('[data-mode="text"]').click(); at(.1, .62, "pointerdown", $("pdfPrev")); await wait(200); document.execCommand("insertText", false, q.get("text")); await wait(100); }
      if (q.get("press")) for (const id of q.get("press").split(",")) { $(id).click(); await wait(400); }
      return;
    }
    if (shot === "image") {
      await wait(300);
      if (q.get("open")) {
        $("imgOpen").click(); await wait(500);
        if (q.get("crop")) { const [l, t, r, b] = q.get("crop").split(",").map(Number); document.querySelector("#ratios .pill:nth-child(" + (q.get("ratio") || 1) + ")").click(); window.__imSetCrop && window.__imSetCrop({ l, t, r, b }); }
        if (q.get("size")) document.querySelector('#sizeMode [data-m="' + q.get("size") + '"]').click();
        if (q.get("fmt")) document.querySelector('#fmtSeg [data-f="' + q.get("fmt") + '"]').click();
        await wait(500);
      }
      return;
    }
    if (shot === "stash") return;
    if (shot === "capture" || shot === "color") { await wait(300); if (q.get("menu")) $("appsBtn").click(); return; }
    await wait(200); $("pickSrcFolder").click();
    await wait(200); $("pickDst").click();
    await wait(900);
    if (shot === "setup") return;
    $("startBtn").click();
    if (shot === "done") { await wait(3000); window.__demoApi.finish(); }
    else if (shot === "queue") {                      // two more jobs wait in line behind the running one
      await wait(600); packets();
      $("addMoreBtn").click(); await wait(200);
      $("pickSrcFolder").click(); await wait(900); $("startBtn").click(); await wait(300);
      $("pickFile").click(); await wait(900); $("startBtn").click(); await wait(500);
      if (q.get("go") === "run") $("runStrip").click();
      if (q.get("go") === "finish") { window.__demoApi.finish(); $("runStrip").click(); }
    }
    else { await wait(600); packets(); }
  })();
});
