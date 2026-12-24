/* Digimo Toolbox window logic. Python does the copying; this file only shows it. */
(() => {
  const $ = (id) => document.getElementById(id);
  const body = document.body;
  const root = document.documentElement;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const state = { src: null, dst: null, info: null, timer: null, speeds: [], peak: 0,
                  lastRecentKey: "", lastDone: 0, packetClock: 0, lastFrame: 0 };
  let api = null;

  // ---------- formatting ----------
  const units = ["B", "KB", "MB", "GB", "TB"];
  function bytes(n, digits) {
    if (!n || n < 1) return "0 B";
    let i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
    const v = n / Math.pow(1024, i);
    const d = digits ?? (v >= 100 || i === 0 ? 0 : v >= 10 ? 1 : 2);
    return v.toFixed(d) + " " + units[i];
  }
  function duration(s) {
    if (s == null || !isFinite(s)) return "–";
    s = Math.max(0, Math.round(s));
    if (s < 60) return s + " s";
    const m = Math.floor(s / 60), r = s % 60;
    if (m < 60) return m + " min " + (r ? r + " s" : "");
    const h = Math.floor(m / 60);
    return h + " h " + (m % 60) + " min";
  }
  const plural = (n, w) => n.toLocaleString() + " " + w + (n === 1 ? "" : "s");

  // ---------- theme (auto / light / dark) ----------
  const themes = ["auto", "light", "dark"];
  const themeIcons = { auto: "#i-auto", light: "#i-sun", dark: "#i-moon" };
  const themeNames = { auto: "follow system", light: "light", dark: "dark" };
  function setTheme(t) {
    root.dataset.theme = t;
    $("themeBtn").querySelector("use").setAttribute("href", themeIcons[t]);
    $("themeBtn").setAttribute("aria-label", "Theme: " + themeNames[t]);
    localStorage.setItem("bm-theme", t);
    drawChart();
  }
  $("themeBtn").onclick = () => setTheme(themes[(themes.indexOf(root.dataset.theme) + 1) % 3]);
  setTheme(localStorage.getItem("bm-theme") || "auto");

  // ---------- side panel: close + resize ----------
  function setPanel(open) {
    body.classList.toggle("panel-closed", !open);
    $("panelToggle").setAttribute("aria-expanded", String(open));
    localStorage.setItem("dt-panel", open ? "1" : "0");
  }
  $("panelToggle").onclick = () => setPanel(body.classList.contains("panel-closed"));
  $("panelClose").onclick = () => setPanel(false);
  setPanel(localStorage.getItem("dt-panel") === "1" && innerWidth > 640);

  function setPanelWidth(w) {
    w = Math.max(180, Math.min(360, w));
    root.style.setProperty("--panel-w", w + "px");
    localStorage.setItem("dt-panel-w", w);
  }
  if (localStorage.getItem("dt-panel-w")) setPanelWidth(+localStorage.getItem("dt-panel-w"));
  $("grip").addEventListener("pointerdown", (e) => {
    e.preventDefault();
    body.classList.add("resizing");
    const move = (ev) => setPanelWidth(ev.clientX);
    const up = () => { body.classList.remove("resizing"); removeEventListener("pointermove", move); removeEventListener("pointerup", up); drawChart(); };
    addEventListener("pointermove", move);
    addEventListener("pointerup", up);
  });
  $("grip").addEventListener("keydown", (e) => {
    const w = parseInt(getComputedStyle(root).getPropertyValue("--panel-w"));
    if (e.key === "ArrowLeft") setPanelWidth(w - 20);
    if (e.key === "ArrowRight") setPanelWidth(w + 20);
  });

  // ---------- setup view ----------
  function fillEnd(card, item, kind) {
    card.classList.remove("empty");
    card.classList.remove("picked"); void card.offsetWidth; card.classList.add("picked");
    card.querySelector(".end-name").textContent = item.name;
    card.querySelector(".end-path").textContent = "\u200E" + item.path;
    card.querySelector(".end-ico use").setAttribute("href", kind === "file" ? "#i-file" : kind === "drive" ? "#i-drive" : "#i-folder");
    const d = item.drive;
    if (d) {
      const cap = card.querySelector(".cap");
      cap.hidden = false;
      cap.querySelector(".cap-used").style.width = (d.used / d.total * 100) + "%";
      cap.querySelector(".cap-text").textContent = `${d.name} · ${bytes(d.free)} free of ${bytes(d.total)}`;
    }
  }

  async function pick(which, method) {
    const item = await api[method]();
    if (!item) return;
    if (which === "src") { state.src = item; fillEnd($("fromCard"), item, item.is_folder ? "folder" : "file"); }
    else { state.dst = item; fillEnd($("toCard"), item, "drive"); }
    refreshCheck();
  }
  $("pickFile").onclick = () => pick("src", "pick_file");
  $("pickSrcFolder").onclick = () => pick("src", "pick_folder");
  $("pickDst").onclick = () => pick("dst", "pick_folder");

  // ---------- drag and drop ----------
  // Drop on the window = "send this". Drop a folder on the To card = "put it here".
  // After a drop with no destination yet, the folder chooser opens by itself.
  let dropZone = "src", dragDepth = 0;
  const carriesFiles = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  const inSetup = () => body.dataset.view === "setup" && body.dataset.tool === "move";
  function markZone(zone) {
    dropZone = zone;
    $("fromCard").classList.toggle("drop-on", zone === "src");
    $("toCard").classList.toggle("drop-on", zone === "dst");
  }
  function endDrag() {
    dragDepth = 0;
    body.classList.remove("dragging");
    $("fromCard").classList.remove("drop-on");
    $("toCard").classList.remove("drop-on");
    $("imgStage").classList.remove("drop-on");
    $("batchStage").classList.remove("drop-on");
    $("pdfStage").classList.remove("drop-on");
  }
  function dropNote(text) { $("dropNote").textContent = text; $("dropNote").hidden = !text; }
  addEventListener("dragenter", (e) => {
    // files dragged in while another tool is open: go to Shift, which takes them
    const tl = body.dataset.tool;
    if (carriesFiles(e) && !["move", "image", "pdf"].includes(tl) && body.dataset.view === "setup") setTool("move");
    if (carriesFiles(e) && tl === "image") { dragDepth++; $("imgStage").classList.add("drop-on"); $("batchStage").classList.add("drop-on"); }
    if (carriesFiles(e) && tl === "pdf") { dragDepth++; $("pdfStage").classList.add("drop-on"); }
    if (carriesFiles(e) && inSetup()) { dragDepth++; body.classList.add("dragging"); } });
  addEventListener("dragleave", (e) => { if (carriesFiles(e) && --dragDepth <= 0) endDrag(); });
  addEventListener("dragover", (e) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = (inSetup() || ["image", "pdf"].includes(body.dataset.tool)) ? "copy" : "none";
    if (inSetup()) markZone(e.target.closest && e.target.closest("#toCard") ? "dst" : "src");
  });
  addEventListener("drop", (e) => { e.preventDefault(); const z = dropZone; endDrag(); dropZone = z; });

  window.bmDropped = async (items) => {
    if (body.dataset.tool === "image") { imgDropped(items); return; }
    if (body.dataset.tool === "pdf") { pdfDropped(items); return; }
    const zone = dropZone;
    dropZone = "src";
    if (!inSetup() || !items || !items.length) return;
    const first = items[0];
    if (zone === "dst") {
      if (!first.is_folder) { dropNote("The To box needs a folder. Drop the file anywhere else to send it."); return; }
      state.dst = first; fillEnd($("toCard"), first, "drive");
      dropNote("");
    } else {
      state.src = first; fillEnd($("fromCard"), first, first.is_folder ? "folder" : "file");
      dropNote(items.length > 1 ? `Took “${first.name}”. Digimo Toolbox sends one file or folder at a time; put several in one folder to send them together.` : "");
    }
    const asking = zone === "src" && !state.dst;
    refreshCheck();
    if (asking) pick("dst", "pick_folder");
  };

  document.querySelectorAll('input[name="mode"], input[name="clash"]').forEach((r) => r.addEventListener("change", updateSummary));

  const mode = () => document.querySelector('input[name="mode"]:checked').value;
  const clash = () => document.querySelector('input[name="clash"]:checked').value;

  let checkRun = 0;
  async function refreshCheck() {
    state.info = null;
    const run = ++checkRun;
    if (!state.src || !state.dst) { updateSummary(); return; }
    updateSummary();
    const counting = (n, b) => {
      $("summary").innerHTML = `<div class="sum-card counting"><span class="pill wait">Counting…</span>`
        + (n ? `<span><b>${plural(n, "file")}</b></span><span><b>${bytes(b)}</b> so far</span>` : "") + `</div>`;
    };
    counting(0, 0);
    if (!api.check_start) {                        // browser demo
      state.info = await api.check(state.src.path, state.dst.path);
      if (run === checkRun) updateSummary();
      return;
    }
    await api.check_start(state.src.path, state.dst.path);
    while (run === checkRun) {
      const s = await api.check_status();
      if (run !== checkRun) return;
      if (s && s.done) { state.info = s.info; updateSummary(); return; }
      if (s) counting(s.files, s.bytes);
      await new Promise((r) => setTimeout(r, 200));
    }
  }

  function updateSummary() {
    const info = state.info, s = $("summary"), btn = $("startBtn");
    if (!info && state.src && state.dst && s.querySelector(".counting")) {
      // still counting: only refresh the button text and leave the live count alone
      btn.textContent = btnLabel();
      btn.disabled = true;
      return;
    }
    btn.textContent = btnLabel();
    btn.disabled = true;
    const add = $("toCard").querySelector(".cap-add");
    add.style.width = "0";
    $("clashSet").hidden = !(info && info.exists);
    if (!info) { s.innerHTML = ""; return; }
    if (info.error) { s.innerHTML = `<div class="sum-card"><span class="pill bad">${esc(info.error)}</span></div>`; return; }

    const instant = mode() === "move" && info.same_drive && !info.exists;
    const needs = info.same_drive ? 0 : info.bytes;
    const extra = needs ? claimed(state.dst.drive) : 0;      // already promised to this drive by the running job and the queue
    const fits = needs + extra <= info.free;
    let status;
    if (instant) status = `<span class="pill">Same drive, so the move is instant</span>`;
    else if (!fits) status = extra
      ? `<span class="pill bad together">Not enough space together with the others in the queue: needs ${bytes(needs + extra)}, ${bytes(info.free)} free</span>`
      : `<span class="pill bad">Not enough space: needs ${bytes(needs)}, ${bytes(info.free)} free</span>`;
    else status = `<span class="pill">Fits · ${bytes(info.free - needs - extra)} free</span>`;
    s.innerHTML = `<div class="sum-card"><span><b>${plural(info.files, "file")}</b></span><span><b>${bytes(info.bytes)}</b></span>${status}</div>`;

    // Show on the destination bar how much space the transfer will take
    const d = state.dst.drive;
    if (d && needs) { add.style.width = Math.min(100 - d.used / d.total * 100, needs / d.total * 100) + "%"; add.classList.toggle("over", !fits); }
    btn.disabled = !fits;
  }
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---------- run + queue ----------
  // Python keeps the line of jobs. Each job carries a small "meta" note from this window
  // (names, sizes), so the run view never depends on what is chosen on the setup page.
  let last = null, queueKey = "";
  const isEnded = (s) => ["done", "cancelled", "failed"].includes(s.state) && !s.more;
  const busy = () => !!last && !isEnded(last);
  const btnLabel = () => busy() ? "Queue" : "Start";

  function makeMeta() {
    const i = state.info;
    return { name: state.src.name, src_drive: state.src.drive?.name || "", dst_name: state.dst.name,
             dst_path: state.dst.path, dst_drive: state.dst.drive || null, same_drive: !!i.same_drive,
             bytes: i.bytes, files: i.files, mode: mode(), target: i.target };
  }
  // bytes already promised to the same drive by the running job and the jobs waiting in line
  function claimed(drive) {
    if (!drive || !busy()) return 0;
    const same = (m) => m && m.dst_drive && m.dst_drive.name === drive.name && !m.same_drive;
    let n = 0;
    if (same(last.meta)) n += Math.max(0, (last.meta.bytes || last.total_bytes) - last.done_bytes);
    for (const it of last.queue || []) if (same(it.meta)) n += it.meta.bytes || 0;
    return n;
  }

  function showView(v) {
    body.dataset.view = v;
    if (v === "run") startFrames();
    updateStrip();
  }
  function beginRun() {
    state.jobId = null; state.pendingDone = false; state.finishing = false; queueKey = "";
    dropNote("");
    showView("run");
    clearInterval(state.timer);
    state.timer = setInterval(poll, 250);
    poll();
  }
  // a job (the first one, or the next one in line) takes over the run view
  function newJob(s) {
    state.jobId = s.job_id; state.run = s.meta || {};
    Object.assign(state, { speeds: [], peak: 0, lastRecentKey: "", lastLogged: 0, targetPct: 0, lastDone: 0, packetClock: 0, stopping: false });
    $("log").innerHTML = "";
    const m = state.run;
    $("nodeSrc").querySelector(".node-name").textContent = m.src_drive || "Source";
    $("nodeDst").querySelector(".node-name").textContent = m.dst_drive?.name || "Destination";
    $("nodeSrc").querySelector(".node-sub").textContent = m.mode === "move" ? "Moving" : "Copying";
    $("nodeDst").querySelector(".node-sub").textContent = m.dst_name || "";
    const d = m.dst_drive, dst = $("nodeDst");
    if (d) {
      dst.querySelector(".cap-used").style.width = (d.used / d.total * 100) + "%";
      dst.querySelector(".cap-add").style.width = "0";
      dst.querySelector(".cap-todo").style.width = (m.same_drive ? 0 : (m.bytes || 0) / d.total * 100) + "%";
    }
    paintPct(0);
    $("cancelBtn").textContent = "Cancel";
  }

  $("startBtn").onclick = async () => {
    if (!state.src || !state.dst || !state.info) return;
    const meta = makeMeta();
    if (busy()) {
      const r = await api.queue_add(state.src.path, state.dst.path, mode(), clash(), meta);
      if (!r) return;
      if (r.started) { beginRun(); return; }          // the job before had just finished: this one runs now
      const name = state.src.name;
      resetSource();
      dropNote(`Added “${name}” to the queue. It starts by itself when the one before has finished.`);
      poll();
      return;
    }
    const ok = await api.start(state.src.path, state.dst.path, mode(), clash(), meta);
    if (ok) beginRun();
  };
  $("addMoreBtn").onclick = () => showView("setup");
  $("cancelBtn").onclick = () => { state.stopping = true; $("cancelBtn").textContent = "Stopping…"; api.cancel(); };
  $("runStrip").onclick = () => {
    if (last && isEnded(last) && state.pendingDone) { state.pendingDone = false; showView("done"); }
    else showView("run");
  };

  // the line of waiting jobs (shown on the setup page and under the progress)
  function renderQueue(s) {
    const q = s.queue || [];
    const key = q.map((x) => x.id).join(",");
    if (key === queueKey) return;
    queueKey = key;
    const html = q.length
      ? `<div class="queue-head"><span>Queue (${q.length})</span><button class="queue-clear" data-clear>Clear</button></div><ul class="queue-list">`
        + q.map((it, i) => `<li><span class="q-no">${i + 1}</span><span class="q-text"><b title="${esc(it.name)}">&lrm;${esc(it.name)}</b>`
          + `<small>${it.mode === "move" ? "Move" : "Copy"} to ${esc(it.meta.dst_name || "")}${it.meta.bytes ? " · " + bytes(it.meta.bytes) : ""}</small></span>`
          + `<button class="q-x" data-id="${it.id}" aria-label="Remove ${esc(it.name)} from the queue" title="Remove"><svg><use href="#i-x"/></svg></button></li>`).join("")
        + `</ul>`
      : "";
    for (const id of ["queueBox", "runQueue"]) { $(id).innerHTML = html; $(id).hidden = !q.length; }
  }
  for (const id of ["queueBox", "runQueue"]) {
    $(id).addEventListener("click", async (e) => {
      const x = e.target.closest(".q-x"), c = e.target.closest(".queue-clear");
      if (x) await api.queue_remove(+x.dataset.id);
      else if (c) await api.queue_clear();
      else return;
      poll();
    });
  }

  // the bar on the setup page while a job runs in the background
  function updateStrip() {
    const el = $("runStrip");
    const ended = !!last && isEnded(last);
    const show = !!last && body.dataset.view === "setup" && (!ended || state.pendingDone);
    el.hidden = !show;
    if (!show) return;
    el.classList.toggle("finished", ended);
    if (ended) {
      $("runStripText").textContent = "Finished";
      $("runStripGo").textContent = "View";
      return;
    }
    const m = last.meta || {}, pct = last.total_bytes ? Math.floor(last.done_bytes / last.total_bytes * 100) : 0;
    const waiting = (last.queue || []).length;
    $("runStripText").textContent = `${m.mode === "move" ? "Moving" : "Copying"} “${m.name || ""}” · ${pct}%` + (waiting ? ` · ${waiting} waiting` : "");
    $("runStripGo").textContent = "View";
  }

  async function poll() {
    const s = await api.status();
    if (!s) return;
    const wasBusy = busy();
    if (s.job_id !== state.jobId) newJob(s);
    last = s;
    render(s);
    renderQueue(s);
    const end = isEnded(s);
    body.classList.toggle("active", !end);
    updateStrip();
    if (wasBusy !== busy()) updateSummary();
    if (end && !state.finishing) {
      state.finishing = true;
      clearInterval(state.timer);
      setTimeout(() => showDone(s), s.instant ? 500 : 900);
    }
  }

  function render(s) {
    const pct = s.total_bytes ? (s.done_bytes / s.total_bytes) * 100 : (s.state === "done" ? 100 : 0);
    const shown = pct >= 99.95 && s.state !== "done" ? 99 : Math.floor(pct);
    $("pct").textContent = shown;
    $("gauge").setAttribute("aria-valuenow", shown);
    state.targetPct = pct;
    if (reduceMotion || performance.now() - state.lastFrame > 500) paintPct(pct);
    $("gaugeSub").textContent = s.state === "checking" ? (s.total_files ? "Counting · " + plural(s.total_files, "file") : "Preparing")
      : s.state === "cleaning" ? "Cleaning"
      : `${bytes(s.done_bytes)} of ${bytes(s.total_bytes)}`;

    $("tSent").textContent = bytes(s.done_bytes);
    $("tSentSub").textContent = "of " + bytes(s.total_bytes);
    $("tFiles").textContent = s.done_files.toLocaleString();
    $("tFilesSub").textContent = "of " + s.total_files.toLocaleString() + (s.skipped ? ` · ${s.skipped} skipped` : "") + (s.error_count ? ` · ${s.error_count} failed` : "");
    $("tSpeed").textContent = s.speed > 0 ? bytes(s.speed) + "/s" : "–";
    $("tLeft").textContent = s.left != null ? duration(s.left) : "–";
    $("tLeftSub").textContent = duration(s.elapsed) + " elapsed";

    $("curName").textContent = "\u200E" + (s.current || "–");
    $("curSize").textContent = s.current_size ? `${bytes(s.current_done)} of ${bytes(s.current_size)}` : "";
    $("curBar").style.width = s.current_size ? Math.min(100, s.current_done / s.current_size * 100) + "%" : "0";

    const d = (state.run || {}).dst_drive, dst = $("nodeDst");
    if (d && !(state.run || {}).same_drive) {
      dst.querySelector(".cap-add").style.width = (s.done_bytes / d.total * 100) + "%";
      dst.querySelector(".cap-todo").style.width = ((s.total_bytes - s.done_bytes) / d.total * 100) + "%";
    }

    if (s.state === "running") {
      state.speeds.push(s.speed);
      if (state.speeds.length > 160) state.speeds.shift();
      state.peak = Math.max(state.peak, s.speed);
      $("chartPeak").textContent = "peak " + bytes(state.peak) + "/s";
      drawChart();
    }
    state.rate = s.speed;
    if (!state.stopping) $("cancelBtn").textContent = s.more ? "Skip" : "Cancel";
    renderLog(s);
  }

  // Activity panel
  function renderLog(s) {
    const key = s.done_files + ":" + s.error_count;
    $("panelStats").innerHTML =
      `<div class="row"><span>Arrived</span><b>${s.done_files - s.skipped - s.error_count}</b></div>` +
      (s.skipped ? `<div class="row"><span>Skipped</span><b>${s.skipped}</b></div>` : "") +
      (s.error_count ? `<div class="row"><span>Failed</span><b style="color:var(--bad)">${s.error_count}</b></div>` : "");
    if (key === state.lastRecentKey) return;
    state.lastRecentKey = key;
    const icon = { copied: "#i-check", moved: "#i-check", skipped: "#i-skip", error: "#i-x" };
    const errs = Object.fromEntries(s.errors.map((e) => [e.name, e.error]));
    const fresh = s.done_files - (state.lastLogged || 0);
    state.lastLogged = s.done_files;
    $("log").innerHTML = s.recent.slice().reverse().map((r, i) =>
      `<li class="${i < fresh ? "new" : ""}"><span class="st ${r.status}"><svg><use href="${icon[r.status] || "#i-check"}"/></svg></span>` +
      `<span class="nm" title="${esc(r.name)}">&lrm;${esc(r.name)}</span><span class="sz">${bytes(r.size)}</span>` +
      (r.status === "error" ? `<span class="err-msg">${esc(errs[r.name] || "Failed")}</span>` : "") + `</li>`).join("")
      || `<li class="empty">Empty</li>`;
  }

  // Flying file packets: more and faster as the speed goes up
  // The number and the lane glide smoothly towards the real percentage
  function paintPct(p) {
    state.shownPct = p;
    $("laneFill").style.width = p + "%";
  }
  function startFrames() { if (!state.frameOn) { state.frameOn = true; requestAnimationFrame(frame); } }
  function frame(t) {
    if (body.dataset.view !== "run") { state.frameOn = false; return; }
    const dt = state.lastFrame ? Math.min(100, t - state.lastFrame) : 16;
    state.lastFrame = t;
    const cur = state.shownPct || 0, tgt = state.targetPct || 0;
    if (Math.abs(tgt - cur) > 0.01) paintPct(cur + (tgt - cur) * Math.min(1, dt / 180));
    if (!reduceMotion && body.classList.contains("active") && state.rate > 0) {
      const mbps = state.rate / 1048576;
      const perSec = Math.min(9, 1.2 + Math.log2(1 + mbps) * 0.9);
      state.packetClock += dt / 1000 * perSec;
      while (state.packetClock >= 1) { state.packetClock -= 1; spawnPacket(mbps); }
    }
    requestAnimationFrame(frame);
  }
  function spawnPacket(mbps) {
    const lane = $("lane");
    if (lane.childElementCount > 18) return;
    const p = document.createElement("div");
    p.className = "packet";
    const dur = Math.max(0.7, 2.1 - Math.log2(1 + mbps) * 0.13);
    p.style.setProperty("--w", lane.clientWidth + "px");
    p.style.setProperty("--dur", dur + "s");
    p.style.setProperty("--y", (Math.random() * 12 - 6).toFixed(1) + "px");
    p.addEventListener("animationend", () => p.remove());
    lane.appendChild(p);
  }

  // Speed chart (canvas)
  function drawChart() {
    const c = $("chart");
    if (!c || !c.clientWidth) return;
    const dpr = devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
    c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext("2d");
    g.scale(dpr, dpr);
    const css = getComputedStyle(root);
    const accent = css.getPropertyValue("--accent").trim(), line = css.getPropertyValue("--line").trim(), muted = css.getPropertyValue("--muted").trim();
    const data = state.speeds, max = Math.max(1, state.peak) * 1.15;
    g.strokeStyle = line; g.lineWidth = 1; g.setLineDash([3, 4]);
    for (let i = 1; i <= 3; i++) { const y = Math.round(h * i / 4) + .5; g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.stroke(); }
    g.setLineDash([]);
    if (data.length < 2) return;
    const step = w / 159, x0 = w - (data.length - 1) * step;
    const pt = (v, i) => [x0 + i * step, h - 4 - (v / max) * (h - 12)];
    g.beginPath();
    data.forEach((v, i) => { const [x, y] = pt(v, i); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, accent + "55"); grad.addColorStop(1, accent + "00");
    g.lineTo(w, h); g.lineTo(x0, h); g.closePath(); g.fillStyle = grad; g.fill();
    g.beginPath();
    data.forEach((v, i) => { const [x, y] = pt(v, i); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.strokeStyle = accent; g.lineWidth = 2; g.lineJoin = "round"; g.stroke();
    const [lx, ly] = pt(data[data.length - 1], data.length - 1);
    g.beginPath(); g.arc(lx - 1, ly, 4, 0, 7); g.fillStyle = accent; g.fill();
    g.fillStyle = muted; g.font = "11px " + css.getPropertyValue("--font");
    g.fillText(bytes(max / 1.15) + "/s", 4, 14);
  }
  addEventListener("resize", drawChart);

  // ---------- done ----------
  function showDone(s) {
    const badge = $("badge"), use = $("badgeUse"), m = state.run || {}, b = s.batch;
    const many = !!b && b.jobs > 1;
    badge.className = "badge";
    let title, text;
    if (many) {
      if (b.problems) { use.setAttribute("href", "#i-x"); badge.classList.add("bad"); setPanel(true); }
      else if (b.stopped) { use.setAttribute("href", "#i-x"); badge.classList.add("warn"); }
      else use.setAttribute("href", "#i-check");
      title = b.problems ? "Problems" : b.stopped ? "Finished" : "Done";
      text = `${plural(b.jobs, "job")}: ${b.ok} done` + (b.stopped ? `, ${b.stopped} stopped` : "") + (b.problems ? `, ${b.problems} with problems` : "") + ".";
    } else if (s.state === "done") {
      use.setAttribute("href", "#i-check");
      title = s.mode === "move" ? "Moved" : "Copied";
      text = s.instant ? "Same drive, so it was moved instantly." :
        `${plural(s.done_files - s.skipped, "file")} arrived safely in ${esc(m.dst_name || "")}.` + (s.skipped ? ` ${s.skipped} skipped.` : "");
    } else if (s.state === "cancelled") {
      use.setAttribute("href", "#i-x"); badge.classList.add("warn");
      title = "Stopped"; text = s.message;
    } else {
      use.setAttribute("href", "#i-x"); badge.classList.add("bad");
      title = "Problems"; text = s.message + " The Activity panel lists each file.";
      setPanel(true);
    }
    $("doneTitle").textContent = title;
    $("doneText").textContent = text;
    const sent = many ? b.bytes : s.done_bytes, files = many ? b.files : s.done_files - s.skipped - s.error_count;
    const took = many ? b.elapsed : s.elapsed;
    $("dSent").textContent = bytes(sent);
    $("dFiles").textContent = files.toLocaleString();
    $("dSpeed").textContent = took > 0.2 && !(s.instant && !many) ? bytes(sent / took) + "/s" : "Instant";
    $("dTime").textContent = took < 1 ? "< 1 s" : duration(took);
    state.revealPath = many ? (b.last_dst || m.dst_path) : (m.target || m.dst_path);
    const label = { done: "Done", cancelled: "Stopped", failed: "Problems" };
    $("doneList").innerHTML = many
      ? `<ul class="queue-list">` + b.rows.map((r, i) => `<li><span class="q-no">${i + 1}</span><span class="q-text"><b title="${esc(r.name)}">&lrm;${esc(r.name)}</b>`
        + `<small>${r.mode === "move" ? "Move" : "Copy"} · ${plural(r.files, "file")} · ${bytes(r.bytes)}${r.failed ? ` · ${r.failed} failed` : ""}</small></span>`
        + `<span class="q-state ${r.state === "done" && !r.failed ? "ok" : r.state === "cancelled" ? "warn" : "bad"}">${r.state === "done" && r.failed ? "Problems" : label[r.state] || r.state}</span></li>`).join("") + `</ul>`
      : "";
    $("doneList").hidden = !many;
    $("cancelBtn").textContent = "Cancel";
    if (body.dataset.view === "run") showView("done");
    else { state.pendingDone = true; updateStrip(); }
  }
  $("revealBtn").onclick = () => api.reveal(state.revealPath || state.dst?.path);
  function resetSource() {
    state.src = null; state.info = null;
    const c = $("fromCard");
    c.className = "end empty";
    c.querySelector(".end-name").textContent = "Drop";
    c.querySelector(".end-path").textContent = "";
    c.querySelector(".cap").hidden = true;
    if (state.dst) api.drive(state.dst.path).then((d) => { state.dst.drive = d; fillEnd($("toCard"), state.dst, "drive"); });
    updateSummary();
  }
  $("againBtn").onclick = () => {
    state.pendingDone = false;
    resetSource();
    showView("setup");
  };

  // ---------- tools: tabs on top + the Apps list ----------
  // Add a new tool here (and its <section class="view view-ID">): the first MAX_TABS get
  // a tab, every tool is in the Apps list.
  const TOOLS = [
    { id: "move", name: "Shift", what: "Files", icon: "#i-move", desc: "Copy or move big files and folders safely." },
    { id: "capture", name: "Snap", what: "Screen", icon: "#i-camera", desc: "Full screen or a box you drag. Saved and copied." },
    { id: "color", name: "Hue", what: "Colors", icon: "#i-pipette", desc: "Pick any color on screen. Codes, matches, saved colors." },
    { id: "image", name: "Morph", what: "Pictures", icon: "#i-image", desc: "Crop, resize, or change a picture to JPG, PNG or WebP." },
    { id: "pdf", name: "Folio", what: "PDF", icon: "#i-pdf", desc: "Make a PDF smaller, remove or separate pages, add a signature or logo." },
  ];
  const MAX_TABS = 5;

  function setTool(id, focus) {
    if (!TOOLS.some((t) => t.id === id)) id = TOOLS[0].id;
    body.dataset.tool = id;
    localStorage.setItem("bm-tool", id);
    document.querySelectorAll(".tab").forEach((b) => {
      const on = b.dataset.tool === id;
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
      if (on && focus) b.focus();
    });
    document.querySelectorAll(".app-item[data-tool]").forEach((b) => b.classList.toggle("on", b.dataset.tool === id));
    if (id === "capture") capRefresh();
    if (id === "color") colRefresh();
    if (id === "image") requestAnimationFrame(imFit);
    if (id === "pdf") requestAnimationFrame(pdFit);
    if (id === "move") requestAnimationFrame(drawChart);
  }
  window.bmOpenTool = (id) => setTool(id);      // the menu bar and tray open a tool directly

  $("tabs").innerHTML = TOOLS.slice(0, MAX_TABS).map((t) =>
    `<button class="tab" role="tab" data-tool="${t.id}" aria-selected="false" title="${esc(t.desc)}">` +
    `<svg><use href="${t.icon}"/></svg><span>${esc(t.name)}</span></button>`).join("");
  $("tabs").addEventListener("click", (e) => { const b = e.target.closest(".tab"); if (b) setTool(b.dataset.tool); });
  $("tabs").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const tabs = [...document.querySelectorAll(".tab")], i = tabs.findIndex((b) => b.dataset.tool === body.dataset.tool);
    const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    setTool(next.dataset.tool, true);
  });

  $("appsMenu").innerHTML = `<h3>Apps</h3>` + TOOLS.map((t) =>
    `<button class="app-item" role="menuitem" data-tool="${t.id}" title="${esc(t.desc)}"><span class="app-ico"><svg><use href="${t.icon}"/></svg></span>` +
    `<span><strong>${esc(t.name)}</strong><small>${esc(t.what)}</small></span></button>`).join("") +
    `<div class="app-item soon" role="menuitem" aria-disabled="true"><span class="app-ico"><svg><use href="#i-plus"/></svg></span>` +
    `<span><strong>Soon</strong></span></div>`;
  function setMenu(open) {
    $("appsMenu").hidden = !open;
    $("appsBtn").setAttribute("aria-expanded", String(open));
    if (open) ($("appsMenu").querySelector(".app-item.on") || $("appsMenu").querySelector(".app-item")).focus();
  }
  $("appsBtn").onclick = (e) => { e.stopPropagation(); setMenu($("appsMenu").hidden); };
  $("appsMenu").addEventListener("click", (e) => {
    const b = e.target.closest(".app-item[data-tool]");
    if (b) { setTool(b.dataset.tool); setMenu(false); }
    e.stopPropagation();
  });
  addEventListener("click", () => setMenu(false));
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("appsMenu").hidden) { setMenu(false); $("appsBtn").focus(); } });

  // ---------- Screen capture tool ----------
  let capBusy = false;
  function capNote(text, bad) {
    const n = $("capNote");
    n.hidden = !text;
    n.textContent = text || "";
    n.classList.toggle("bad", !!bad);
  }
  async function capRefresh(newPath) {
    if (!api || !api.capture_info) return;
    const i = await api.capture_info();
    $("capFolder").textContent = "\u200E" + i.folder;
    $("capFolder").title = i.folder;
    $("capClip").checked = !!i.clipboard;
    $("capNotes").checked = i.notes !== false;
    $("notesRow").hidden = !i.area || i.notesOk === false;
    $("startupRow").hidden = i.startup === null || i.startup === undefined;
    $("startupSw").checked = !!i.startup;
    if (i.mac) {
      $("startupRow").title = "Start with your Mac. Waits quietly in the menu bar, at the top of the screen.";
    }
    $("shotArea").hidden = !i.area;
    $("recentCount").textContent = i.recent.length ? plural(i.recent.length, "picture") : "";
    $("recent").innerHTML = i.recent.map((r) =>
      `<button class="pic${r.path === newPath ? " new" : ""}" data-path="${esc(r.path)}" title="Open ${esc(r.name)}">` +
      `<span class="pic-img" style="background-image:url('${r.thumb || ""}')"></span>` +
      `<span class="pic-name">${esc(r.name.replace(/\.png$/i, ""))}</span></button>`).join("")
      || `<p class="empty">Empty</p>`;
  }
  async function shoot(kind) {
    if (capBusy) return;
    capBusy = true;
    $("shotFull").disabled = $("shotArea").disabled = true;
    capNote(kind === "area" ? "Drag a box over the part you want. Esc cancels." : "Taking the picture…");
    try {
      const r = await api.capture_now(kind);
      if (r.cancelled) capNote("Cancelled. Nothing was saved.");
      else if (!r.path) capNote("Could not take the picture: " + (r.error || "unknown problem"), true);
      else {
        const name = r.path.split(/[\\/]/).pop();
        const size = r.width ? ` (${r.width} × ${r.height})` : "";
        capNote(r.copied ? `Saved ${name}${size} and copied. Ready to paste.`
          : `Saved ${name}${size}.` + (r.error ? " Not copied: " + r.error : ""), !!r.error);
        await capRefresh(r.path);
      }
    } finally {
      capBusy = false;
      $("shotFull").disabled = $("shotArea").disabled = false;
    }
  }
  // A picture taken from the tray: show it in the gallery straight away
  window.bmCaptured = (path) => { if (body.dataset.tool === "capture" && !capBusy) capRefresh(path); };
  $("shotFull").onclick = () => shoot("full");
  $("shotArea").onclick = () => shoot("area");
  $("capOpen").onclick = () => api.capture_open_folder();
  $("capChange").onclick = async () => { if (await api.capture_pick_folder()) capRefresh(); };
  $("capClip").onchange = (e) => api.set_capture_clipboard(e.target.checked);
  $("capNotes").onchange = (e) => api.set_capture_notes(e.target.checked);
  $("startupSw").onchange = (e) => api.set_startup(e.target.checked);
  // ---------- Color picker tool ----------
  const col = { now: null, saved: [], recent: [], busy: false, timer: null };
  const hexOk = (h) => /^#[0-9A-F]{6}$/i.test(h);
  function colNote(text, bad) {
    const n = $("colNote");
    n.textContent = text || ""; n.classList.toggle("bad", !!bad); n.hidden = !text;
    clearTimeout(col.timer);
    if (text && !bad) col.timer = setTimeout(() => { n.hidden = true; }, 5000);
  }
  const chip = (hex) => `<button class="chip${col.now && col.now.hex === hex ? " on" : ""}" data-hex="${hex}" style="background:${hex}" title="${hex}" aria-label="${hex}"></button>`;
  function paintLists() {
    $("savedChips").innerHTML = col.saved.map(chip).join("") || `<p class="empty">Empty</p>`;
    $("savedCount").textContent = col.saved.length ? plural(col.saved.length, "color") : "";
    $("recentChips").innerHTML = col.recent.map(chip).join("") || `<p class="empty">Empty</p>`;
    $("recentClear").hidden = !col.recent.length;
    const on = !!col.now && col.saved.includes(col.now.hex);
    $("colSave").classList.toggle("on", on);
    $("colSave").disabled = !col.now;
    $("colSaveText").textContent = on ? "Saved" : "Save";
  }
  function showColor(d) {
    col.now = d;
    const sw = $("swatch");
    sw.style.background = d.hex;
    sw.style.color = d.text_color;
    $("swatchName").textContent = (d.name_exact ? "" : "≈ ") + d.name;
    $("swatchHex").textContent = d.hex;
    $("colType").classList.remove("bad");
    $("formats").innerHTML = d.formats.map((f) =>
      `<li><button class="fmt" data-copy="${esc(f.value)}" title="Click to copy"><b>${f.label}</b><span>${esc(f.value)}</span><svg><use href="#i-copy"/></svg></button></li>`).join("");
    const cc = (label, ratio, bg, fg) => {
      const grade = ratio >= 7 ? "AAA" : ratio >= 4.5 ? "AA" : ratio >= 3 ? "Large" : "Poor";
      return `<div class="cc" style="background:${bg};color:${fg}"><span>${label}</span><span><b>${ratio.toFixed(1)}</b> <small>${grade}</small></span></div>`;
    };
    $("contrast").innerHTML = cc("White", d.contrast_white, "#FFFFFF", d.hex) + cc("Black", d.contrast_black, "#000000", d.hex);
    const names = { complementary: "Opposite", analogous: "Neighbors", triadic: "Triad", split: "Split", shades: "Shades" };
    const ink = (hex) => { const n = parseInt(hex.slice(1), 16); return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 > 140 ? "#000" : "#fff"; };
    $("matches").innerHTML = Object.entries(d.matches).map(([k, list]) =>
      `<div class="match-row"><span>${names[k]}</span><div class="strip">` +
      list.map((h) => `<button data-hex="${h}" style="background:${h};--ink:${ink(h)}" title="${h}" aria-label="${h}"></button>`).join("") + `</div></div>`).join("");
    paintLists();
  }
  async function useColor(text) {
    const d = await api.color_describe(text);
    if (d) showColor(d);
    return d;
  }
  async function colRefresh() {
    if (!api || !api.color_info) return;
    const i = await api.color_info();
    col.saved = i.saved; col.recent = i.recent;
    $("colCopy").checked = !!i.copy;
    $("colPick").hidden = !i.area;
    if (!col.now && col.recent.length) await useColor(col.recent[0]);
    else paintLists();
  }
  function copyNote(d, copied) {
    colNote(copied ? `Picked ${d.hex} (${d.name}) and copied. Ready to paste.` : `Picked ${d.hex} (${d.name}).`);
  }
  $("colPick").onclick = async () => {
    if (col.busy) return;
    col.busy = true; $("colPick").disabled = true;
    colNote("Click the color you want. Esc cancels.");
    try {
      const d = await api.color_pick();
      if (d.cancelled) colNote("Cancelled.");
      else if (d.error) colNote(d.error, true);
      else { showColor(d); copyNote(d, d.copied); await colRefresh(); }
    } finally { col.busy = false; $("colPick").disabled = false; }
  };
  window.bmColorPicked = async (d) => { showColor(d); await colRefresh(); if (body.dataset.tool === "color") copyNote(d, d.copied); };
  $("colType").addEventListener("input", async (e) => {
    const v = e.target.value.trim();
    if (!v) { e.target.classList.remove("bad"); return; }
    const d = await api.color_describe(v);
    e.target.classList.toggle("bad", !d && v.length > 2);
    if (d) showColor(d);
  });
  $("colType").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
  $("colSave").onclick = async () => {
    if (!col.now) return;
    const on = !col.saved.includes(col.now.hex);
    col.saved = await api.color_save(col.now.hex, on);
    paintLists();
  };
  $("colCopy").onchange = (e) => api.set_color_copy(e.target.checked);
  $("recentClear").onclick = async () => { col.recent = await api.color_clear_recent(); paintLists(); };
  async function copyValue(text, el) {
    const err = await api.color_copy_text(text);
    if (err) { colNote("Could not copy: " + err, true); return; }
    el.classList.add("done");
    colNote("Copied " + text);
    setTimeout(() => el.classList.remove("done"), 1200);
  }
  $("formats").addEventListener("click", (e) => { const b = e.target.closest(".fmt"); if (b) copyValue(b.dataset.copy, b); });
  $("swatch").onclick = () => { if (col.now) copyValue(col.now.hex, $("swatch")); };
  for (const id of ["matches", "savedChips", "recentChips"]) {
    $(id).addEventListener("click", (e) => { const b = e.target.closest("[data-hex]"); if (b) useColor(b.dataset.hex); });
  }

  // ---------- Image tool ----------
  const im = { loaded: false, W: 0, H: 0, sc: 1, hasAlpha: false, srcBytes: "", crop: null, ratio: null,
               mode: "same", fmt: localStorage.getItem("bm-img-fmt") || "jpg", lock: true, drag: null,
               run: 0, timer: null, noteTimer: null, est: "", busy: false };
  const clampN = (v, a, b) => Math.max(a, Math.min(b, v));
  function imNote(text, bad, revealPath) {
    const n = $("imgNote");
    n.textContent = text || ""; n.hidden = !text; n.classList.toggle("bad", !!bad);
    if (text && revealPath) {
      const b = document.createElement("button");
      b.className = "link-btn"; b.textContent = "Show"; b.title = "Show in folder"; b.onclick = () => api.image_reveal(revealPath);
      n.append(b);
    }
    clearTimeout(im.noteTimer);
    if (text && !bad) im.noteTimer = setTimeout(() => { n.hidden = true; }, revealPath ? 14000 : 6000);
  }
  function imLoad(r) {
    if (!r) return;
    if (r.error) { imNote(r.error, true); return; }
    Object.assign(im, { loaded: true, W: r.width, H: r.height, hasAlpha: !!r.has_alpha, srcBytes: r.bytes_text || "", crop: null, ratio: null, est: "", mode: "same" });
    const own = { JPEG: "jpg", PNG: "png", WEBP: "webp" }[r.format];
    if (own) im.fmt = own; else if (!localStorage.getItem("bm-img-fmt")) im.fmt = "png";
    $("imgPrev").src = r.preview;
    $("imgDrop").hidden = true; $("imgWrap").hidden = false; $("imgSteps").disabled = false;
    body.dataset.img = "1";
    $("imgInfo").textContent = [r.name, `${r.width} × ${r.height}`, r.format, r.bytes_text].filter(Boolean).join(" · ");
    for (const b of $("ratios").children) b.classList.toggle("on", !b.dataset.r);
    setSizeMode("same"); setFmt(im.fmt, true);
    imNote("");
    imFit(); drawCrop(); imUpdate();
  }
  function imFit() {
    if (!im.loaded) return;
    const st = $("imgStage"), sw = st.clientWidth - 28, sh = st.clientHeight - 28;
    if (sw < 40 || sh < 40) return;
    const w = Math.max(1, Math.round(im.W * Math.min(sw / im.W, sh / im.H, 3)));
    const h = Math.max(1, Math.round(im.H * (w / im.W)));
    im.sc = w / im.W;
    $("imgPrev").style.width = w + "px"; $("imgPrev").style.height = h + "px";
    drawCrop();
  }
  new ResizeObserver(imFit).observe($("imgStage"));

  window.__imSetCrop = (b) => setCrop(b);      // only used by the preview helper
  // --- the crop box ---
  function drawCrop() {
    const c = $("crop");
    if (!im.crop) { c.hidden = true; $("cropReset").hidden = true; $("cropHint").hidden = false; return; }
    const { l, t, r, b } = im.crop, s = im.sc;
    c.hidden = false;
    Object.assign(c.style, { left: l * s + "px", top: t * s + "px", width: (r - l) * s + "px", height: (b - t) * s + "px" });
    $("cropSize").textContent = `${Math.round(r) - Math.round(l)} × ${Math.round(b) - Math.round(t)}`;
    $("cropReset").hidden = false; $("cropHint").hidden = true;
  }
  function setCrop(box) {
    if (box) {
      const W = im.W, H = im.H;
      box = { l: clampN(box.l, 0, W), r: clampN(box.r, 0, W), t: clampN(box.t, 0, H), b: clampN(box.b, 0, H) };
    }
    im.crop = box; drawCrop(); syncPx(); imUpdate();
  }
  const minSide = () => Math.max(6, 14 / im.sc);
  function cornerBox(fx, fy, px, py, ratio) {
    const sx = px >= fx ? 1 : -1, sy = py >= fy ? 1 : -1;
    let w = Math.abs(px - fx), h = Math.abs(py - fy);
    if (ratio) {
      if (w / ratio > h) h = w / ratio; else w = h * ratio;
      const maxW = sx > 0 ? im.W - fx : fx, maxH = sy > 0 ? im.H - fy : fy;
      if (w > maxW) { w = maxW; h = w / ratio; }
      if (h > maxH) { h = maxH; w = h * ratio; }
    }
    return { l: sx > 0 ? fx : fx - w, r: sx > 0 ? fx + w : fx, t: sy > 0 ? fy : fy - h, b: sy > 0 ? fy + h : fy };
  }
  function handleBox(box, hd, p, ratio) {
    let { l, t, r, b } = box;
    const N = hd.includes("n"), S = hd.includes("s"), Wd = hd.includes("w"), E = hd.includes("e"), min = minSide();
    if (hd.length === 2 && ratio) return cornerBox(Wd ? r : l, N ? b : t, p.x, p.y, ratio);
    if (!ratio) {
      if (Wd) l = Math.min(p.x, r - min);
      if (E) r = Math.max(p.x, l + min);
      if (N) t = Math.min(p.y, b - min);
      if (S) b = Math.max(p.y, t + min);
      return { l, t, r, b };
    }
    const cx = (l + r) / 2, cy = (t + b) / 2;
    if (Wd || E) {
      let w = Math.max(Wd ? r - p.x : p.x - l, min), h = w / ratio;
      const maxH = 2 * Math.min(cy, im.H - cy);
      if (h > maxH) { h = maxH; w = h * ratio; }
      const maxW = Wd ? r : im.W - l;
      if (w > maxW) { w = maxW; h = w / ratio; }
      if (Wd) l = r - w; else r = l + w;
      return { l, r, t: cy - h / 2, b: cy + h / 2 };
    }
    let h = Math.max(N ? b - p.y : p.y - t, min), w = h * ratio;
    const maxW = 2 * Math.min(cx, im.W - cx);
    if (w > maxW) { w = maxW; h = w / ratio; }
    const maxH = N ? b : im.H - t;
    if (h > maxH) { h = maxH; w = h * ratio; }
    if (N) t = b - h; else b = t + h;
    return { l: cx - w / 2, r: cx + w / 2, t, b };
  }
  function imPoint(e) {
    const rc = $("imgPrev").getBoundingClientRect();
    return { x: clampN((e.clientX - rc.left) / im.sc, 0, im.W), y: clampN((e.clientY - rc.top) / im.sc, 0, im.H) };
  }
  const wrap = $("imgWrap");
  wrap.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !im.loaded) return;
    const p = imPoint(e), hd = e.target.dataset && e.target.dataset.h;
    if (hd && im.crop) im.drag = { type: "handle", hd, box: { ...im.crop } };
    else if (im.crop && e.target.closest("#crop")) im.drag = { type: "move", start: p, box: { ...im.crop } };
    else im.drag = { type: "new", start: p, moved: false };
    wrap.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  wrap.addEventListener("pointermove", (e) => {
    const d = im.drag;
    if (!d) return;
    const p = imPoint(e);
    if (d.type === "new") {
      if (!d.moved && Math.hypot(p.x - d.start.x, p.y - d.start.y) * im.sc < 6) return;
      d.moved = true;
      setCrop(cornerBox(d.start.x, d.start.y, p.x, p.y, im.ratio));
    } else if (d.type === "handle") {
      setCrop(handleBox(d.box, d.hd, p, im.ratio));
    } else {
      const bw = d.box.r - d.box.l, bh = d.box.b - d.box.t;
      const l = clampN(d.box.l + p.x - d.start.x, 0, im.W - bw), t = clampN(d.box.t + p.y - d.start.y, 0, im.H - bh);
      setCrop({ l, t, r: l + bw, b: t + bh });
    }
  });
  const endDragCrop = () => {
    const d = im.drag; im.drag = null;
    if (d && d.type === "new" && im.crop && (im.crop.r - im.crop.l) * im.sc < 10) setCrop(null);
    else if (d && d.type === "new" && !d.moved) setCrop(null);     // a plain click clears the box
  };
  wrap.addEventListener("pointerup", endDragCrop);
  wrap.addEventListener("pointercancel", endDragCrop);
  function fitRatio() {
    const r = im.ratio, c = im.crop || { l: 0, t: 0, r: im.W, b: im.H };
    const cx = (c.l + c.r) / 2, cy = (c.t + c.b) / 2;
    let w = c.r - c.l, h = c.b - c.t;
    if (w / h > r) w = h * r; else h = w / r;
    setCrop({ l: cx - w / 2, r: cx + w / 2, t: cy - h / 2, b: cy + h / 2 });
  }
  $("ratios").addEventListener("click", (e) => {
    const b = e.target.closest(".pill");
    if (!b) return;
    im.ratio = b.dataset.r ? +b.dataset.r : null;
    for (const x of $("ratios").children) x.classList.toggle("on", x === b);
    if (im.ratio) fitRatio();
  });
  $("cropReset").onclick = () => {
    im.ratio = null;
    for (const b of $("ratios").children) b.classList.toggle("on", !b.dataset.r);
    setCrop(null);
  };

  // --- size and type ---
  const baseSize = () => im.crop
    ? [Math.max(1, Math.round(im.crop.r) - Math.round(im.crop.l)), Math.max(1, Math.round(im.crop.b) - Math.round(im.crop.t))]
    : [im.W, im.H];
  function resizeOpts() {
    if (im.mode === "percent") return { mode: "percent", percent: Math.max(1, +$("pctIn").value || 100) };
    if (im.mode === "size") return { mode: "size", w: +$("wIn").value || null, h: +$("hIn").value || null, keep: false };
    return null;
  }
  function outSize() {
    const [bw, bh] = baseSize(), r = resizeOpts();
    if (!r) return [bw, bh];
    if (r.mode === "percent") return [Math.max(1, Math.round(bw * r.percent / 100)), Math.max(1, Math.round(bh * r.percent / 100))];
    return [r.w || bw, r.h || bh];
  }
  const cropOpt = () => im.crop ? [Math.round(im.crop.l), Math.round(im.crop.t), Math.round(im.crop.r), Math.round(im.crop.b)] : null;
  const imOpts = () => ({ crop: cropOpt(), resize: resizeOpts(), format: im.fmt, quality: +$("qIn").value });
  function syncPx() {            // keep the shape when the crop changes under a locked size
    if (im.mode !== "size" || !im.lock) return;
    const [bw, bh] = baseSize(), w = +$("wIn").value;
    if (w) $("hIn").value = Math.max(1, Math.round(w * bh / bw));
  }
  function setSizeMode(m) {
    im.mode = m;
    for (const b of $("sizeMode").children) b.classList.toggle("on", b.dataset.m === m);
    $("sizePercent").hidden = m !== "percent"; $("sizePx").hidden = m !== "size";
    if (m === "size") { const [bw, bh] = baseSize(); $("wIn").value = bw; $("hIn").value = bh; }
    if (m === "percent") for (const b of $("pctPills").children) b.classList.toggle("on", +b.dataset.p === (+$("pctIn").value));
    imUpdate();
  }
  $("sizeMode").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setSizeMode(b.dataset.m); });
  $("pctIn").addEventListener("input", () => { for (const b of $("pctPills").children) b.classList.toggle("on", +b.dataset.p === +$("pctIn").value); imUpdate(); });
  $("pctPills").addEventListener("click", (e) => { const b = e.target.closest(".pill"); if (b) { $("pctIn").value = b.dataset.p; $("pctIn").dispatchEvent(new Event("input")); } });
  $("wIn").addEventListener("input", () => { if (im.lock) { const [bw, bh] = baseSize(), w = +$("wIn").value; $("hIn").value = w ? Math.max(1, Math.round(w * bh / bw)) : ""; } imUpdate(); });
  $("hIn").addEventListener("input", () => { if (im.lock) { const [bw, bh] = baseSize(), h = +$("hIn").value; $("wIn").value = h ? Math.max(1, Math.round(h * bw / bh)) : ""; } imUpdate(); });
  $("lockBtn").onclick = () => {
    im.lock = !im.lock;
    $("lockBtn").classList.toggle("on", im.lock); $("lockBtn").setAttribute("aria-pressed", im.lock);
    $("lockBtn").title = im.lock ? "Keep the shape (locked)" : "Free shape (unlocked)";
    syncPx(); imUpdate();
  };
  $("pxPills").addEventListener("click", (e) => { const b = e.target.closest(".pill"); if (b) { $("wIn").value = b.dataset.w; $("wIn").dispatchEvent(new Event("input")); } });
  const FMT_HINT = {
    png: "Sharpest",
    jpg: "Small",
    webp: "Smallest",
  };
  function setFmt(f, quiet) {
    im.fmt = f;
    if (!quiet) localStorage.setItem("bm-img-fmt", f);
    for (const b of $("fmtSeg").children) b.classList.toggle("on", b.dataset.f === f);
    $("qRow").hidden = f === "png";
    $("fmtHint").textContent = FMT_HINT[f] + (f === "jpg" && im.hasAlpha ? ". See-through parts become white." : "");
    imUpdate();
  }
  $("fmtSeg").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setFmt(b.dataset.f); });
  $("qIn").addEventListener("input", () => { $("qVal").textContent = $("qIn").value; imUpdate(); });
  function resultLine(extra) {
    const [w, h] = outSize();
    $("resultLine").innerHTML = extra || `<b>${w} × ${h}</b>${im.est ? ` · ${im.srcBytes ? esc(im.srcBytes) + " → " : ""}<b>≈ ${esc(im.est)}</b>` : ""}`;
  }
  function imUpdate() {
    if (!im.loaded) return;
    resultLine();
    clearTimeout(im.timer);
    const run = ++im.run;
    im.timer = setTimeout(async () => {
      const r = await api.image_estimate(imOpts());
      if (run !== im.run) return;
      if (r.error) { $("resultLine").innerHTML = `<span class="bad-text">${esc(r.error)}</span>`; return; }
      im.est = r.bytes_text || "";
      resultLine();
    }, 280);
  }

  // --- open, paste, save, copy ---
  $("imgOpen").onclick = async () => imLoad(await api.image_open_dialog());
  $("imgPaste").onclick = async () => imLoad(await api.image_paste());
  function imgDropped(items) {
    const folder = (items || []).find((i) => i.is_folder);
    const f = (items || []).find((i) => !i.is_folder);
    if (bt.running) { imNote("Wait until the folder is finished, or press Stop.", true); return; }
    if (body.dataset.imgmode === "folder") {
      if (folder) { batchLook(folder.path); return; }
      if (f) setImgMode("one"); else return;          // a picture file: open it as one picture
    } else if (folder && !f) { setImgMode("folder"); batchLook(folder.path); return; }
    if (!f) { imNote("Drop a picture file or a folder here.", true); return; }
    api.image_open(f.path).then(imLoad);
  }
  addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v" && body.dataset.tool === "image" && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) {
      e.preventDefault(); $("imgPaste").click();
    }
  });
  $("imgSave").onclick = async () => {
    if (im.busy || !im.loaded) return;
    im.busy = true; $("imgSave").disabled = true;
    try {
      const r = await api.image_save(imOpts());
      if (r.error) imNote(r.error, true);
      else imNote(`Saved ${r.name} (${r.width} × ${r.height}, ${r.bytes_text}) ${r.next_to_original ? "next to the original." : "in Pictures."}`, false, r.path);
    } finally { im.busy = false; $("imgSave").disabled = false; }
  };
  $("imgCopy").onclick = async () => {
    if (im.busy || !im.loaded) return;
    const r = await api.image_copy(imOpts());
    if (r.error) imNote("Could not copy: " + r.error, true); else imNote(`Copied (${r.width} × ${r.height}). Ready to paste.`);
  };

  // ---------- Image tool: whole folder ----------
  const bt = { folder: null, mode: "keep", fmt: localStorage.getItem("bm-batch-fmt") || "jpg", running: false, timer: null, last: null };
  function setImgMode(m) {
    if (bt.running && m !== "folder") { imNote("Wait until the folder is finished, or press Stop.", true); return; }
    body.dataset.imgmode = m;
    for (const b of $("imgMode").children) b.classList.toggle("on", b.dataset.mode === m);
    if (m === "one") requestAnimationFrame(imFit);
  }
  $("imgMode").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setImgMode(b.dataset.mode); });
  const bOpts = () => ({
    format: bt.fmt, quality: +$("bQ").value, subfolders: $("bSub").checked,
    size: bt.mode === "fit" ? { mode: "fit", w: +$("bW").value || null, h: +$("bH").value || null, no_enlarge: $("bNoEnlarge").checked } : { mode: "keep" },
  });
  function bShow(which) {
    for (const id of ["bEmpty", "bReady", "bRun", "bDone"]) $(id).hidden = id !== which;
  }
  const pl = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
  function bPlanText() {
    const o = bOpts(), name = { png: "PNG", jpg: "JPG", webp: "WebP" }[o.format];
    const box = o.size.w && o.size.h ? `fitted inside <b>${o.size.w} × ${o.size.h}</b>`
      : o.size.w ? `made <b>at most ${o.size.w} wide</b>` : `made <b>at most ${o.size.h} high</b>`;
    const size = o.size.mode === "fit"
      ? `Each picture is ${box}. The shape is kept, nothing is stretched${o.size.no_enlarge ? ", and small pictures stay small" : ""}.`
      : "Each picture keeps its own size.";
    return `All are saved as <b>${name}</b> in a new folder, <b>${esc(bt.folder.name)}-converted</b>. Your originals are not touched. ${size}`;
  }
  function bRefresh() {
    const f = bt.folder, ok = !!f && f.pictures > 0 && !bt.running;
    $("batchSteps").disabled = !f || bt.running;
    $("batchGo").disabled = !ok;
    $("batchPick").disabled = bt.running;
    for (const b of $("imgMode").children) b.disabled = bt.running;
    $("bFit").hidden = bt.mode !== "fit";
    for (const b of $("bSizeMode").children) b.classList.toggle("on", b.dataset.m === bt.mode);
    for (const b of $("bFmt").children) b.classList.toggle("on", b.dataset.f === bt.fmt);
    $("bQRow").hidden = bt.fmt === "png";
    $("bFmtHint").textContent = FMT_HINT[bt.fmt];
    $("bResult").innerHTML = f
      ? (f.pictures ? `<b>${pl(f.pictures, "picture", "pictures")}</b>` : `<span class="bad-text">No pictures in this folder.</span>`)
      : "&nbsp;";
    if (f && !bt.running && !$("bReady").hidden) $("bPlan").innerHTML = bPlanText();
  }
  function batchShowFolder(r) {
    bt.folder = r;
    body.dataset.bfolder = "1";
    $("bName").textContent = r.name; $("bName").title = r.path;
    $("bCounts").textContent = r.pictures
      ? `${pl(r.pictures, "picture", "pictures")} · ${r.bytes_text}`
      : "Empty";
    const bits = [];
    if (r.folders) bits.push(pl(r.folders, "sub-folder", "sub-folders"));
    if (r.other) bits.push(`${pl(r.other, "other file", "other files")} will be skipped`);
    $("bOther").textContent = bits.join(" · ");
    bShow("bReady");
    $("bPlan").innerHTML = r.pictures ? bPlanText() : "Pick another folder, or tick “Subfolders”.";
    bRefresh();
  }
  async function batchLook(path) {
    if (bt.running) return;
    const r = await api.batch_folder(path, $("bSub").checked);
    if (!r) return;
    if (r.error) { imNote(r.error, true); return; }
    imNote("");
    batchShowFolder(r);
  }
  $("batchPick").onclick = async () => {
    if (bt.running) return;
    const r = await api.batch_pick($("bSub").checked);
    if (!r) return;
    if (r.error) { imNote(r.error, true); return; }
    imNote("");
    batchShowFolder(r);
  };
  $("bSizeMode").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { bt.mode = b.dataset.m; bRefresh(); } });
  $("bPills").addEventListener("click", (e) => { const b = e.target.closest(".pill"); if (b) { $("bW").value = b.dataset.w; $("bH").value = b.dataset.h; bRefresh(); } });
  for (const id of ["bW", "bH", "bNoEnlarge"]) $(id).addEventListener("input", bRefresh);
  $("bFmt").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { bt.fmt = b.dataset.f; localStorage.setItem("bm-batch-fmt", bt.fmt); bRefresh(); } });
  $("bQ").addEventListener("input", () => { $("bQVal").textContent = $("bQ").value; });
  $("bSub").addEventListener("change", () => { if (bt.folder && !bt.running) batchLook(bt.folder.path); });

  async function batchStart() {
    if (bt.running || !bt.folder) return;
    const o = bOpts();
    if (o.size.mode === "fit" && !o.size.w && !o.size.h) { imNote("Type a width, a height, or both.", true); return; }
    const r = await api.batch_start(bt.folder.path, o);
    if (r.error) { imNote(r.error, true); return; }
    imNote("");
    bt.running = true; bt.last = null;
    $("bRunTitle").textContent = "Converting…";
    $("bBar").style.width = "0%";
    $("bRunCount").textContent = `0 of ${r.total.toLocaleString()}`;
    $("bCurrent").textContent = "";
    $("bCancel").disabled = false; $("bCancel").textContent = "Stop";
    bShow("bRun"); bRefresh();
    bPoll();
  }
  $("batchGo").onclick = batchStart;
  function bPoll() {
    clearTimeout(bt.timer);
    bt.timer = setTimeout(async () => {
      let s;
      try { s = await api.batch_status(); } catch (e) { bPoll(); return; }
      bt.last = s;
      if (s.state === "running") {
        $("bBar").style.width = (s.percent || 0) + "%";
        $("bRunCount").textContent = `${s.done.toLocaleString()} of ${s.total.toLocaleString()}`;
        $("bCurrent").textContent = s.current || "";
        bPoll();
      } else {
        batchFinished(s);
      }
    }, 250);
  }
  $("bCancel").onclick = () => { $("bCancel").disabled = true; $("bCancel").textContent = "Stopping…"; api.batch_cancel(); };
  function batchFinished(s) {
    bt.running = false;
    const stopped = s.state === "cancelled", failedAll = s.state === "failed" || (s.ok === 0 && s.done > 0);
    $("bDoneTitle").textContent = stopped ? "Stopped" : failedAll ? "Failed" : "Done";
    const icon = $("bDoneIcon");
    icon.classList.toggle("warn", stopped || failedAll);
    icon.firstElementChild.setAttribute("href", stopped || failedAll ? "#i-x" : "#i-check");
    let line = `${pl(s.ok, "picture", "pictures")} converted`;
    if (s.failed) line += ` · ${s.failed.toLocaleString()} could not be read`;
    if (stopped) line += ` · ${(s.total - s.done).toLocaleString()} not done`;
    $("bDoneLine").textContent = s.message ? s.message : line;
    $("bDoneSizes").textContent = s.ok ? `${s.bytes_in_text} → ${s.bytes_out_text} · ${s.elapsed_text}` : "";
    const list = $("bProblems");
    list.hidden = !s.problems.length;
    list.innerHTML = s.problems.map((p) => `<li><b>${esc(p.name)}</b> — ${esc(p.error)}</li>`).join("") +
      (s.problems_more ? `<li>…and ${s.problems_more.toLocaleString()} more</li>` : "");
    $("bReveal").hidden = !s.out_folder;
    bShow("bDone"); bRefresh();
  }
  $("bReveal").onclick = () => { if (bt.last && bt.last.out_folder) api.batch_reveal(bt.last.out_folder); };
  $("bAgain").onclick = () => {
    if (bt.folder) batchShowFolder(bt.folder); else bShow("bEmpty");
    bRefresh();
  };
  bRefresh();
  setImgMode("one");

  // ---------- PDF tool ----------
  // Pages keep their number from the opened file (i). Deleted ones are only marked until Save.
  const pd = { info: null, pages: [], cur: 0, undo: [], stamps: [], on: null, level: "medium", busy: false, timer: null, run: 0, seen: null };
  const pdLeft = () => pd.pages.filter((p) => !p.gone);
  const pdPicked = () => { const t = pdLeft().filter((p) => p.tick); return t.length ? t : pdLeft().filter((p) => p.i === pd.cur); };
  function pdNote(text, bad, path) {
    const n = $("pdfNote");
    n.textContent = text || ""; n.hidden = !text; n.classList.toggle("bad", !!bad);
    if (path) {
      const b = document.createElement("button");
      b.className = "link-btn"; b.textContent = "Show"; b.title = "Show in folder"; b.onclick = () => api.image_reveal(path);
      n.append(b);
    }
    clearTimeout(pd.timer);
    if (text && !bad) pd.timer = setTimeout(() => { n.hidden = true; }, path ? 14000 : 6000);
  }
  function pdLoad(r) {
    if (!r) return;
    if (r.error) { pdNote(r.error, true); return; }
    Object.assign(pd, { info: r, pages: r.pages.map((s, i) => ({ i, w: s.w, h: s.h, tick: false, gone: false })), cur: 0, undo: [], stamps: [], on: null });
    $("pdfSteps").disabled = false; $("pdfDrop").hidden = true; $("pdfPage").hidden = false; $("pdfThumbs").hidden = false;
    pdNote(r.signed ? "This PDF has a digital signature. A new copy will not keep it." : "");
    pdThumbs(); pdShow(0);
  }
  function pdThumbs() {
    if (pd.seen) pd.seen.disconnect();
    $("pdfThumbs").innerHTML = pdLeft().map((p) => `<div class="thumb" data-i="${p.i}"><button class="view-page" aria-label="Page ${p.i + 1}"></button>` +
      `<input type="checkbox" aria-label="Tick page ${p.i + 1}"${p.tick ? " checked" : ""}><span>${p.i + 1}</span></div>`).join("");
    // Small pictures are drawn only when they scroll into sight, so a long PDF opens at once.
    const fill = async (t) => {
      const p = pd.pages[+t.dataset.i], info = pd.info;
      p.thumb = p.thumb || await api.pdf_page(p.i, 108);
      if (p.thumb && info === pd.info) t.querySelector(".view-page").innerHTML = `<img src="${p.thumb}" alt="">`;
    };
    pd.seen = new IntersectionObserver((list) => list.forEach((e) => { if (e.isIntersecting) { pd.seen.unobserve(e.target); fill(e.target); } }),
      { root: $("pdfThumbs"), rootMargin: "0px 200px" });
    document.querySelectorAll(".thumb").forEach((t, n) => { if (n < 12 || pd.pages[+t.dataset.i].thumb) fill(t); else pd.seen.observe(t); });
    pdMark();
  }
  function pdMark() {
    const left = pdLeft(), ticked = left.filter((p) => p.tick).length;
    document.querySelectorAll(".thumb").forEach((t) => {
      const on = +t.dataset.i === pd.cur;
      t.classList.toggle("on", on);
      t.querySelector(".view-page").setAttribute("aria-current", on ? "page" : "false");
    });
    $("pdfCount").textContent = ticked ? `${ticked} of ${left.length}` : left.length;
    $("pdfUndo").disabled = !pd.undo.length;
    $("pdfDelete").disabled = pdPicked().length >= left.length;
    $("pdfSplit").disabled = left.length < 2;
    $("pdfSave").disabled = pd.busy || (!pd.level && !pd.stamps.length && left.length === pd.pages.length);
    $("pdfInfo").textContent = pd.info ? `${pd.info.name} · ${pd.info.bytes_text}` : "";
  }
  async function pdShow(i) {
    pd.cur = i;
    const run = ++pd.run, img = $("pdfPrev");
    img.alt = "Page " + (i + 1);
    if (pd.pages[i].thumb) img.src = pd.pages[i].thumb; else img.removeAttribute("src");
    pdFit(); pdMark();
    const t = document.querySelector(`.thumb[data-i="${i}"]`);
    if (t) {                                  // sideways only: the window itself must not jump
      const row = $("pdfThumbs"), a = t.offsetLeft - row.offsetLeft, b = a + t.offsetWidth;
      if (a < row.scrollLeft) row.scrollLeft = a - 8; else if (b > row.scrollLeft + row.clientWidth) row.scrollLeft = b - row.clientWidth + 8;
    }
    const url = await api.pdf_page(i, 1400);
    if (run !== pd.run) return;
    if (url) img.src = url; else pdNote("This page cannot be shown.", true);
  }
  function pdFit() {
    if (!pd.info) return;
    const st = $("pdfStage"), p = pd.pages[pd.cur], sw = st.clientWidth - 28, sh = st.clientHeight - 28;
    if (sw < 40 || sh < 40) return;
    const k = Math.min(sw / p.w, sh / p.h);
    $("pdfPage").style.width = p.w * k + "px"; $("pdfPage").style.height = p.h * k + "px";
    pdPaint();
  }
  new ResizeObserver(pdFit).observe($("pdfStage"));

  // --- signature and logo: x, y and w are parts of the page, so they fit any size ---
  function pdHold(s) {                       // keep it whole and on the page
    const p = pd.pages[pd.cur], tall = (w) => w * p.w / s.ratio / p.h;
    s.w = clampN(s.w, 0.03, Math.min(1, s.ratio * p.h / p.w));
    s.x = clampN(s.x, 0, 1 - s.w); s.y = clampN(s.y, 0, Math.max(0, 1 - tall(s.w)));
  }
  function pdPaint(focus) {
    $("pdfStamps").innerHTML = pd.stamps.filter((s) => s.page === null || s.page === pd.cur).map((s) =>
      `<div class="stamp${s === pd.on ? " on" : ""}" data-id="${s.id}" tabindex="0" role="img" aria-label="${s.kind}. Arrow keys move it, Delete removes it." ` +
      `style="left:${s.x * 100}%;top:${s.y * 100}%;width:${s.w * 100}%"><img src="${s.preview}" alt="" draggable="false"><i></i><button title="Remove" aria-label="Remove"><svg><use href="#i-x"/></svg></button></div>`).join("");
    $("pdfAllRow").hidden = !pd.on; $("pdfAll").checked = !!pd.on && pd.on.page === null;
    if (focus && pd.on) { const el = document.querySelector(`.stamp[data-id="${pd.on.id}"]`); if (el) el.focus({ preventScroll: true }); }
    pdMark();
  }
  function pdAdd(r, kind) {
    if (!r) return;
    if (r.error) { pdNote(r.error, true); return; }
    const s = { ...r, kind, page: pd.cur, w: 0.3, x: 0, y: 0 };
    if (kind === "Signature") { s.x = 0.6; s.y = 0.82; } else { s.x = 0.06; s.y = 0.04; }
    pdHold(s); pd.stamps.push(s); pd.on = s; pdPaint(true);
  }
  const pdStampOf = (el) => pd.stamps.find((s) => s.id === el.dataset.id);
  function pdRemove(s) { pd.stamps = pd.stamps.filter((x) => x !== s); pd.on = null; pdPaint(); }
  $("pdfStage").addEventListener("pointerdown", (e) => {
    const el = e.target.closest(".stamp");
    if (!el) { if (pd.on) { pd.on = null; pdPaint(); } return; }
    const s = pdStampOf(el);
    if (e.target.closest("button")) { pdRemove(s); return; }
    e.preventDefault();
    const rc = $("pdfPage").getBoundingClientRect(), from = { x: e.clientX, y: e.clientY, s: { ...s } }, grow = e.target.tagName === "I";
    pd.on = s; pdPaint(true);
    const move = (m) => {
      const dx = (m.clientX - from.x) / rc.width, dy = (m.clientY - from.y) / rc.height;
      if (grow) s.w = Math.min(from.s.w + dx, 1 - s.x, (1 - s.y) * s.ratio * rc.height / rc.width); else { s.x = from.s.x + dx; s.y = from.s.y + dy; }
      pdHold(s);
      const now = document.querySelector(`.stamp[data-id="${s.id}"]`);
      if (now) Object.assign(now.style, { left: s.x * 100 + "%", top: s.y * 100 + "%", width: s.w * 100 + "%" });
    };
    const up = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); };
    addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up);
  });
  $("pdfStamps").addEventListener("focusin", (e) => {
    const el = e.target.closest(".stamp"), s = el && pdStampOf(el);
    if (s && s !== pd.on) { pd.on = s; pdPaint(true); }
  });
  $("pdfStamps").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) pdRemove(pdStampOf(b.closest(".stamp"))); });
  $("pdfStamps").addEventListener("keydown", (e) => {
    const s = pd.on, step = e.shiftKey ? 0.05 : 0.01, go = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!s || e.target.tagName === "BUTTON") return;
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); pdRemove(s); }
    else if (e.key === "+" || e.key === "-") { s.w += e.key === "+" ? 0.02 : -0.02; pdHold(s); pdPaint(true); }
    else if (go) { e.preventDefault(); s.x += go[0] * step; s.y += go[1] * step; pdHold(s); pdPaint(true); }
  });
  $("pdfAll").onchange = (e) => { if (pd.on) { pd.on.page = e.target.checked ? null : pd.cur; pdPaint(); } };
  $("pdfLogo").onclick = async () => pdAdd(await api.pdf_logo(), "Logo");

  // --- the drawing pad ---
  const pad = { ctx: $("padInk").getContext("2d"), last: null };
  const padClear = () => pad.ctx.clearRect(0, 0, $("padInk").width, $("padInk").height);
  const padAt = (e) => { const c = $("padInk"), r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) * c.width / r.width, y: (e.clientY - r.top) * c.height / r.height }; };
  $("pdfSign").onclick = () => { padClear(); $("pdfPad").showModal(); };
  $("padClear").onclick = padClear;
  $("padCancel").onclick = () => $("pdfPad").close();
  $("padDone").onclick = async () => {
    const r = await api.pdf_sign($("padInk").toDataURL("image/png"));
    $("pdfPad").close();
    pdAdd(r, "Signature");
  };
  $("padInk").addEventListener("pointerdown", (e) => { pad.last = pad.mid = padAt(e); $("padInk").setPointerCapture(e.pointerId); });
  $("padInk").addEventListener("pointermove", (e) => {
    if (!pad.last) return;
    const p = padAt(e), mid = { x: (pad.last.x + p.x) / 2, y: (pad.last.y + p.y) / 2 }, c = pad.ctx;
    c.strokeStyle = "#0b1220"; c.lineWidth = 6; c.lineCap = c.lineJoin = "round";
    c.beginPath(); c.moveTo(pad.mid.x, pad.mid.y); c.quadraticCurveTo(pad.last.x, pad.last.y, mid.x, mid.y); c.stroke();   // round curves, not corners
    pad.last = p; pad.mid = mid;
  });
  for (const n of ["pointerup", "pointercancel"]) $("padInk").addEventListener(n, () => { pad.last = null; });

  // --- open, pages, save ---
  function pdMayReplace() {
    if (pd.busy) { pdNote("Wait until saving is finished.", true); return false; }
    return true;
  }
  $("pdfOpen").onclick = async () => { if (pdMayReplace()) pdLoad(await api.pdf_open_dialog()); };
  function pdfDropped(items) {
    const f = (items || []).find((i) => !i.is_folder);
    if (!pdMayReplace()) return;
    if (!f) { pdNote("Drop a PDF here.", true); return; }
    api.pdf_open(f.path).then(pdLoad);
  }
  $("pdfThumbs").addEventListener("click", (e) => { const b = e.target.closest(".view-page"); if (b) { pd.on = null; pdShow(+b.parentNode.dataset.i); } });
  $("pdfThumbs").addEventListener("change", (e) => { pd.pages[+e.target.closest(".thumb").dataset.i].tick = e.target.checked; pdMark(); });
  $("pdfDelete").onclick = () => {
    const go = pdPicked();
    if (go.length >= pdLeft().length) return;
    go.forEach((p) => { p.gone = true; p.tick = false; });
    pd.undo.push(go.map((p) => p.i)); pd.on = null;
    const left = pdLeft();
    pdThumbs(); pdShow((left.find((p) => p.i >= pd.cur) || left[left.length - 1]).i);
  };
  $("pdfUndo").onclick = () => {
    const back = pd.undo.pop();
    if (!back) return;
    back.forEach((i) => { pd.pages[i].gone = false; });
    pdThumbs(); pdShow(back[0]);
  };
  $("pdfLevel").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    pd.level = b.dataset.l;
    for (const x of $("pdfLevel").children) x.classList.toggle("on", x === b);
    pdMark();
  });
  async function pdSave(what, pages, btn) {
    if (pd.busy || !pd.info || !pages.length) return;
    const name = btn.textContent;
    pd.busy = true; $("pdfSteps").disabled = true; btn.textContent = "Saving…"; pdNote("");
    try {
      const r = await api.pdf_save({ what, pages: pages.map((p) => p.i), level: pd.level || null, stamps: pd.stamps.map(({ id, page, x, y, w }) => ({ id, page, x, y, w })) });
      if (r.error) pdNote(r.error, true);
      else if (r.same) pdNote("This PDF is already as small as it gets. Nothing was saved.");
      else if (what === "split") pdNote(`Saved ${plural(r.count, "PDF")} in ${r.name}.`, false, r.path);
      else pdNote(`Saved ${r.name} · ${what === "save" ? r.before_text + " → " : ""}${r.after_text}`, false, r.path);
    } finally { pd.busy = false; $("pdfSteps").disabled = false; btn.textContent = name; pdMark(); }
  }
  $("pdfSave").onclick = () => pdSave("save", pdLeft(), $("pdfSave"));
  $("pdfExtract").onclick = () => pdSave("extract", pdPicked(), $("pdfExtract"));
  $("pdfSplit").onclick = () => pdSave("split", pdLeft(), $("pdfSplit"));


  // Drag the line between tools and gallery. Limits: tools 232-420 px, gallery at least 220 px.
  function setCapLeft(w, save) {
    const view = document.querySelector(".view-capture");
    const room = view.clientWidth - 32 - 13 - 220;
    w = Math.round(Math.max(232, Math.min(420, room, w)));
    root.style.setProperty("--cap-left", w + "px");
    if (save) localStorage.setItem("dt-cap-left", w);
  }
  if (localStorage.getItem("dt-cap-left")) root.style.setProperty("--cap-left", localStorage.getItem("dt-cap-left") + "px");
  $("capSplit").addEventListener("pointerdown", (e) => {
    e.preventDefault();
    body.classList.add("cap-resizing");
    const left = document.querySelector(".cap-tools").getBoundingClientRect().left;
    const move = (ev) => setCapLeft(ev.clientX - left - 7);
    const up = (ev) => { setCapLeft(ev.clientX - left - 7, true); body.classList.remove("cap-resizing"); removeEventListener("pointermove", move); removeEventListener("pointerup", up); };
    addEventListener("pointermove", move);
    addEventListener("pointerup", up);
  });
  $("capSplit").addEventListener("keydown", (e) => {
    const w = document.querySelector(".cap-tools").getBoundingClientRect().width;
    if (e.key === "ArrowLeft") setCapLeft(w - 20, true);
    if (e.key === "ArrowRight") setCapLeft(w + 20, true);
  });
  $("capSplit").addEventListener("dblclick", () => { root.style.removeProperty("--cap-left"); localStorage.removeItem("dt-cap-left"); });

  $("recent").addEventListener("click", (e) => { const b = e.target.closest(".pic"); if (b) api.open_file(b.dataset.path); });

  // ---------- connect to Python (or a demo when opened in a browser) ----------
  function ready(a) {
    api = a;
    Promise.resolve(a.version()).then((v) => { $("ver").textContent = /^[0-9]/.test(v) ? "v" + v : v; });
    setTool(localStorage.getItem("bm-tool") || "move");
  }
  setTool(localStorage.getItem("bm-tool") || "move");
  if (window.pywebview && window.pywebview.api) ready(window.pywebview.api);
  else window.addEventListener("pywebviewready", () => ready(window.pywebview.api));
  if (location.search.includes("demo") && window.BigMoveDemo) ready(window.__demoApi = window.BigMoveDemo());
})();
