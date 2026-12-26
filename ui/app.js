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
    card.querySelector(".end-name").translate = false;         // a name, not a text of the app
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
    $("mediaList").parentNode.classList.remove("drop-on");
  }
  function dropNote(text) { $("dropNote").textContent = text; $("dropNote").hidden = !text; }
  addEventListener("dragenter", (e) => {
    // files dragged in while another tool is open: go to Shift, which takes them
    const tl = body.dataset.tool;
    if (carriesFiles(e) && !["move", "image", "pdf", "stash", "media", "links", "pulse"].includes(tl) && body.dataset.view === "setup") setTool("move");
    if (carriesFiles(e) && tl === "image") { dragDepth++; $("imgStage").classList.add("drop-on"); $("batchStage").classList.add("drop-on"); }
    if (carriesFiles(e) && tl === "pdf") { dragDepth++; $("pdfStage").classList.add("drop-on"); }
    if (carriesFiles(e) && tl === "media") { dragDepth++; $("mediaList").parentNode.classList.add("drop-on"); }
    if (carriesFiles(e) && inSetup()) { dragDepth++; body.classList.add("dragging"); } });
  addEventListener("dragleave", (e) => { if (carriesFiles(e) && --dragDepth <= 0) endDrag(); });
  addEventListener("dragover", (e) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = (inSetup() || ["image", "pdf", "media"].includes(body.dataset.tool)) ? "copy" : "none";
    if (inSetup()) markZone(e.target.closest && e.target.closest("#toCard") ? "dst" : "src");
  });
  addEventListener("drop", (e) => { e.preventDefault(); const z = dropZone; endDrag(); dropZone = z; });

  window.bmDropped = async (items) => {
    if (["stash", "links", "pulse"].includes(body.dataset.tool)) return;
    if (body.dataset.tool === "image") { imgDropped(items); return; }
    if (body.dataset.tool === "pdf") { pdfDropped(items); return; }
    if (body.dataset.tool === "media") { mdAdd(items.map((i) => i.path)); return; }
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
        + q.map((it, i) => `<li><span class="q-no">${i + 1}</span><span class="q-text"><b translate="no" title="${esc(it.name)}">&lrm;${esc(it.name)}</b>`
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
      `<span class="nm" translate="no" title="${esc(r.name)}">&lrm;${esc(r.name)}</span><span class="sz">${bytes(r.size)}</span>` +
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
      ? `<ul class="queue-list">` + b.rows.map((r, i) => `<li><span class="q-no">${i + 1}</span><span class="q-text"><b translate="no" title="${esc(r.name)}">&lrm;${esc(r.name)}</b>`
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
    c.querySelector(".end-name").translate = true;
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
    { id: "pdf", name: "Folio", what: "PDF", icon: "#i-pdf", desc: "Make a PDF smaller, remove or separate pages, write, highlight, fill in forms, sign." },
    { id: "stash", name: "Stash", what: "Details", icon: "#i-card", desc: "Your name, phone, address and more, ready to put in a PDF." },
    { id: "media", name: "Depot", what: "Media", icon: "#i-media", desc: "Your pictures, videos and sound in one place, on this computer." },
    { id: "links", name: "Hub", what: "Links", icon: "#i-link", desc: "Your documents and websites, sorted in folders, one click away." },
    { id: "pulse", name: "Pulse", what: "Computer", icon: "#i-pulse", desc: "What is in this computer, how its drives are doing, and what can be cleaned up." },
  ];
  const MAX_TABS = 9;

  function setTool(id, focus) {
    setMode("tools");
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
    if (id === "pdf") { requestAnimationFrame(pdFit); stLoad(); }
    if (id === "stash") stLoad();
    if (id === "media") mdLoad();
    if (id === "links") lkLoad();
    if (id === "pulse") plShow();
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
      `<span class="pic-name" translate="no">${esc(r.name.replace(/\.png$/i, ""))}</span></button>`).join("")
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
  // ---------- Media library ----------
  const md = { items: [], kind: "", thumbs: new Map(), busy: false };
  const MD_WORD = { "": "file", picture: "picture", video: "video", audio: "sound" };
  function mdNote(text, bad) {
    const n = $("mediaNote");
    n.textContent = text || ""; n.hidden = !text; n.classList.toggle("bad", !!bad);
  }
  // Pictures are drawn only when they scroll into sight, so a big library opens at once
  const mdEye = new IntersectionObserver((seen) => seen.forEach(async (s) => {
    if (!s.isIntersecting) return;
    mdEye.unobserve(s.target);
    const path = s.target.dataset.path;
    if (!md.thumbs.has(path)) md.thumbs.set(path, await api.media_thumb(path));
    const url = md.thumbs.get(path);
    if (url) { const box = s.target.querySelector(".pic-img"); box.style.backgroundImage = `url('${url}')`; box.innerHTML = ""; }
  }), { rootMargin: "200px" });
  function mdPaint() {
    const list = md.items.filter((i) => !md.kind || i.kind === md.kind);
    $("mediaCount").textContent = list.length ? plural(list.length, MD_WORD[md.kind]) : "";
    mdEye.disconnect();
    $("mediaList").innerHTML = list.map((i) =>
      `<button class="pic" data-path="${esc(i.path)}" data-kind="${i.kind}" title="Open ${esc(i.name)} (${bytes(i.bytes)})">` +
      `<span class="pic-img"><svg><use href="#${{ picture: "i-image", video: "i-play", audio: "i-sound" }[i.kind]}"/></svg></span>` +
      `<span class="pic-name" translate="no">${esc(i.name)}</span></button>`).join("")
      || `<p class="empty">${md.items.length ? "Empty" : "Drop pictures, videos or sound here, or click Add."}</p>`;
    $("mediaList").querySelectorAll('[data-kind="picture"]').forEach((b) => mdEye.observe(b));
  }
  async function mdLoad() {
    if (!api || !api.media_list) { mdPaint(); return; }
    const r = await api.media_list();
    if (r.error) { mdNote(r.error, true); return; }
    md.items = r.items;
    mdPaint();
  }
  async function mdAdd(paths) {
    if (md.busy || !paths || !paths.length) return;
    md.busy = true;
    $("mediaAdd").disabled = true;
    mdNote("Adding…");
    try {
      const r = await api.media_add(paths);
      if (r.error) { mdNote(r.error, true); return; }
      const skipped = r.skipped.slice(0, 3).map((s) => `${s.name} (${s.why})`).join(", ");
      mdNote([r.added ? `Added ${plural(r.added, "file")}.` : "", r.same ? `${plural(r.same, "file")} already here.` : "",
        r.skipped.length ? `Not added: ${skipped}${r.skipped.length > 3 ? ` and ${r.skipped.length - 3} more` : ""}.` : ""]
        .filter(Boolean).join(" ") || "No pictures, videos or sound in there.", !!r.skipped.length);
      await mdLoad();
    } finally {
      md.busy = false;
      $("mediaAdd").disabled = false;
    }
  }
  $("mediaAdd").onclick = async () => mdAdd(await api.media_add_dialog());
  $("mediaFolder").onclick = () => api.media_open_folder();
  $("mediaList").addEventListener("click", (e) => { const b = e.target.closest(".pic"); if (b) api.open_file(b.dataset.path); });
  $("mediaKind").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    md.kind = b.dataset.k;
    $("mediaKind").querySelectorAll("button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
    mdPaint();
  });

  // ---------- Saved links ----------
  const lk = { links: [], folder: null, editing: null, ok: false };      // folder null = all, "" = without a folder
  function lkNote(text, bad, undo) {
    const n = $("linkNote");
    n.textContent = text || ""; n.hidden = !text; n.classList.toggle("bad", !!bad);
    if (undo) { const b = document.createElement("button"); b.className = "link-btn"; b.textContent = "Undo"; b.onclick = undo; n.append(" ", b); }
  }
  const lkHost = (url) => url.replace(/^(https?:\/\/|mailto:)(www\.)?/i, "").replace(/\/$/, "");
  function lkPaint() {
    const folders = [...new Set(lk.links.map((l) => l.folder))].sort((a, b) => (!a) - (!b) || a.localeCompare(b));
    if (lk.folder !== null && !folders.includes(lk.folder)) lk.folder = null;
    const named = folders.filter(Boolean);
    $("linkFolders").innerHTML = !named.length ? "" : [null, ...folders].map((f) =>
      `<button class="pill" ${f ? 'translate="no"' : ""} aria-pressed="${f === lk.folder}" ${f === null ? "" : `data-f="${esc(f)}"`}>${f === null ? "All" : esc(f || "Other")}</button>`).join("");
    $("linkFolderList").innerHTML = named.map((f) => `<option value="${esc(f)}"></option>`).join("");
    const words = $("linkFind").value.toLowerCase().split(/\s+/).filter(Boolean);
    const list = lk.links.map((l, i) => ({ ...l, i }))
      .filter((l) => (lk.folder === null || l.folder === lk.folder) && words.every((w) => `${l.name} ${l.url} ${l.folder}`.toLowerCase().includes(w)))
      .sort((a, b) => a.name.localeCompare(b.name));
    $("linkList").innerHTML = list.map((l) =>
      `<li data-i="${l.i}"><button class="link-go" data-do="open" title="Open ${esc(l.url)}"><svg><use href="#i-link"/></svg><b translate="no">${esc(l.name)}</b>` +
      `<span class="muted">${esc(lkHost(l.url))}</span>${lk.folder === null && l.folder ? `<span class="tag" translate="no">${esc(l.folder)}</span>` : ""}</button>` +
      [["copy", "Copy", "i-copy"], ["edit", "Edit", "i-edit"], ["delete", "Delete", "i-trash"]].map(([d, t, ico]) =>
        `<button class="icon-btn" data-do="${d}" title="${t}" aria-label="${t} ${esc(l.name)}"><svg><use href="#${ico}"/></svg></button>`).join("") + `</li>`).join("")
      || `<li class="empty">${lk.links.length ? "Nothing found." : "Click Add to save your first link."}</li>`;
  }
  async function lkLoad() {
    if (!api || !api.links_load) { lkPaint(); return; }
    const r = await api.links_load();
    lk.ok = !r.error;
    $("linkAdd").disabled = !lk.ok;
    if (r.error) { lkNote(r.error, true); return; }
    lk.links = r.links;
    lkPaint();
  }
  async function lkSave(rows) {
    const r = await api.links_save(rows);
    if (r.error) { lkNote(r.error, true); return false; }
    lk.links = r.links;
    lkPaint();
    return true;
  }
  function lkForm(i) {                             // i: the link to change, or null for a new one
    const l = i === null ? { url: "", name: "", folder: lk.folder || "" } : lk.links[i];
    lk.editing = i;
    $("linkUrl").value = l.url; $("linkName").value = l.name; $("linkFolder").value = l.folder;
    $("linkForm").hidden = false;
    lkNote("");
    $("linkUrl").focus();
  }
  const lkClose = () => { $("linkForm").hidden = true; $("linkAdd").focus(); };
  $("linkAdd").onclick = () => lkForm(null);
  $("linkCancel").onclick = lkClose;
  $("linkForm").addEventListener("keydown", (e) => { if (e.key === "Escape") lkClose(); });
  $("linkForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = $("linkUrl").value.trim(), folder = $("linkFolder").value.trim();
    const row = { url, name: $("linkName").value.trim() || lkHost(url), folder };
    const rows = lk.links.slice();
    if (lk.editing === null) rows.push(row); else rows[lk.editing] = row;
    if (!await lkSave(rows)) { $("linkUrl").focus(); return; }
    lkNote(`Saved “${row.name}”.`);
    if (lk.folder !== null && lk.folder !== folder) lk.folder = folder;      // show where it went
    $("linkFind").value = "";
    lkPaint(); lkClose();
  });
  $("linkFind").addEventListener("input", lkPaint);
  $("linkFolders").addEventListener("click", (e) => {
    const b = e.target.closest(".pill");
    if (b) { lk.folder = "f" in b.dataset ? b.dataset.f : null; lkPaint(); }
  });
  $("linkList").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-do]");
    if (!b) return;
    const i = +b.closest("li").dataset.i, l = lk.links[i];
    if (b.dataset.do === "open") { const bad = await api.link_open(l.url); if (bad) lkNote(bad, true); }
    if (b.dataset.do === "copy") { const bad = await api.copy_text(l.url); lkNote(bad ? "Not copied: " + bad : "Copied.", !!bad); }
    if (b.dataset.do === "edit") lkForm(i);
    if (b.dataset.do === "delete") {
      $("linkForm").hidden = true;                 // the numbers of the links change
      if (await lkSave(lk.links.filter((_, n) => n !== i))) {
        lkNote(`Deleted “${l.name}”.`, false, async () => { if (await lkSave([...lk.links, l])) lkNote(""); });
      }
    }
  });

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
    return `All are saved as <b>${name}</b> in a new folder, <b translate="no">${esc(bt.folder.name)}-converted</b>. Your originals are not touched. ${size}`;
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
    list.innerHTML = s.problems.map((p) => `<li><b translate="no">${esc(p.name)}</b> — ${esc(p.error)}</li>`).join("") +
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

  // ---------- Saved details ----------
  // Profiles, one for each person or company. st.items is always the list of the chosen one.
  const st = { profiles: [], cur: 0, starters: [], timer: null, noteTimer: null, broken: false, get items() { return this.profiles[this.cur] ? this.profiles[this.cur].items : []; } };
  function stNote(text, bad, undo) {
    const n = $("stashNote");
    n.textContent = text || ""; n.hidden = !text; n.classList.toggle("bad", !!bad);
    if (undo) { const b = document.createElement("button"); b.className = "link-btn"; b.textContent = "Undo"; b.onclick = () => { stNote(""); undo(); }; n.append(" ", b); }
    clearTimeout(st.noteTimer);
    if (text && !bad) st.noteTimer = setTimeout(() => { n.hidden = true; }, undo ? 12000 : 2500);
  }
  const stTall = (t) => { t.style.height = "auto"; if (t.scrollHeight) t.style.height = t.scrollHeight + 2 + "px"; };
  function stPaint() {
    $("stashProfiles").innerHTML = st.profiles.map((p, n) => `<button class="pill" translate="no" data-n="${n}" aria-pressed="${n === st.cur}">${esc(p.name || "Unnamed")}</button>`).join("");
    const only = st.profiles.length < 2;
    $("stashList").innerHTML = !st.profiles.length ? "" : `<li class="who"><label for="stashName">Profile</label><input id="stashName" value="${esc(st.profiles[st.cur].name)}" placeholder="Name" maxlength="60" spellcheck="false">` +
      `<span></span><button class="icon-btn" data-do="drop" title="${only ? "This is your only profile" : "Delete this profile"}" aria-label="Delete this profile"${only ? " disabled" : ""}><svg><use href="#i-trash"/></svg></button></li>` + st.items.map((i, n) => `<li data-n="${n}"><input value="${esc(i.label)}" placeholder="Label" aria-label="Label" maxlength="100" spellcheck="false">` +
      `<textarea rows="1" placeholder="Empty" aria-label="${esc(i.label || "Detail")}" spellcheck="false">${esc(i.value)}</textarea>` +
      `<button class="icon-btn" data-do="copy" title="Copy" aria-label="Copy"><svg><use href="#i-copy"/></svg></button>` +
      `<button class="icon-btn" data-do="delete" title="Delete" aria-label="Delete"><svg><use href="#i-trash"/></svg></button></li>`).join("");
    $("stashList").querySelectorAll("textarea").forEach(stTall);
  }
  async function stLoad() {
    if (!api || !api.stash_load) return;
    if (!st.ready) {                         // once is enough: after that this window has the newest version
      const r = await api.stash_load();
      if (st.ready) return;
      st.broken = !!r.error; for (const id of ["stashAdd", "stashNew", "stashTry"]) $(id).disabled = st.broken;
      if (r.error) stNote(r.error, true); else { st.profiles = r.profiles; st.cur = r.current; st.starters = r.starters; st.ready = true; }
    }
    stPaint(); pdPills();
  }
  async function stSave() {
    clearTimeout(st.timer); st.timer = null;
    if (st.broken) return;
    const r = await api.stash_save({ current: st.cur, profiles: st.profiles });
    if (r.error) stNote(r.error, true);
    pdPills();
  }
  const stSoon = () => { clearTimeout(st.timer); st.timer = setTimeout(stSave, 400); };
  $("stashList").addEventListener("input", (e) => {
    if (e.target.id === "stashName") {
      st.profiles[st.cur].name = e.target.value;
      $("stashProfiles").children[st.cur].textContent = e.target.value || "Unnamed";
      stSoon(); return;
    }
    const i = st.items[e.target.closest("li").dataset.n];
    if (e.target.tagName === "INPUT") i.label = e.target.value; else { i.value = e.target.value; stTall(e.target); }
    stSoon();
  });
  $("stashList").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-do]");
    if (!b) return;
    if (b.dataset.do === "drop") {
      const at = st.cur, gone = st.profiles.splice(at, 1)[0];
      st.cur = Math.max(0, at - 1); stPaint(); stSave();
      stNote(`Deleted the profile ${gone.name || "Unnamed"}.`, false, () => { st.profiles.splice(at, 0, gone); st.cur = at; stPaint(); stSave(); });
      return;
    }
    const n = +b.closest("li").dataset.n, list = st.items, i = list[n];
    if (b.dataset.do === "copy") { if (i.value) { const err = await api.copy_text(i.value); stNote(err ? "Could not copy: " + err : "Copied", !!err); } return; }
    list.splice(n, 1); stPaint(); stSave();
    stNote(`Deleted ${i.label || "it"}.`, false, () => { list.splice(n, 0, i); stPaint(); stSave(); });
  });
  $("stashProfiles").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { st.cur = +b.dataset.n; stPaint(); stSave(); } });
  $("stashNew").onclick = () => {
    st.profiles.push({ name: tr(`Profile ${st.profiles.length + 1}`), items: st.starters.map((label) => ({ label: tr(label), value: "" })) });
    st.cur = st.profiles.length - 1; stPaint(); stSave();
    $("stashName").focus(); $("stashName").select();
  };
  $("stashAdd").onclick = () => {
    st.items.push({ label: "", value: "" }); stPaint();
    const last = $("stashList").lastElementChild; last.scrollIntoView({ block: "nearest" }); last.querySelector("input").focus();
  };
  addEventListener("blur", () => { if (st.timer) stSave(); });

  // ---------- PDF tool ----------
  // Pages keep their number from the opened file (i). Deleted ones are only marked until Save.
  const pd = { info: null, pages: [], cur: 0, undo: [], items: [], values: {}, on: null, field: null, mode: "", filled: {}, sampleWho: false, level: "", zoom: 0, drawn: 0, busy: false, timer: null, run: 0, seen: null };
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
    Object.assign(pd, { info: r, pages: r.pages.map((s, i) => ({ i, w: s.w, h: s.h, tick: false, gone: false })), cur: 0, undo: [], items: [], values: {}, filled: {}, on: null, field: null, saved: false });
    $("pdfFields").innerHTML = "";                       // the boxes of the PDF that was open before
    pd.sampleWho = !!r.sample && !st.items.some((i) => i.value.trim());
    pd.zoom = 0;
    pdMode(""); pdPills();
    $("pdfSteps").disabled = false; $("pdfDrop").hidden = true; $("pdfPage").hidden = false; $("pdfPages").hidden = false; $("pdfFoot").hidden = false; $("pdfTools").disabled = false;
    pdNote(r.signed ? "This PDF has a digital signature. A new copy will not keep it."
      : r.sample ? "This is a practice form. Choose a profile to fill it in." : r.form ? "This PDF is a form. Choose a profile to fill it in." : "");
    pdThumbs(); pdShow(0);
  }
  function pdThumbs() {
    if (pd.seen) pd.seen.disconnect();
    $("pdfThumbs").innerHTML = pdLeft().map((p) => `<div class="thumb" data-i="${p.i}"><button class="view-page" style="aspect-ratio:${p.w}/${p.h}" aria-label="Page ${p.i + 1}"></button>` +
      `<input type="checkbox" aria-label="Tick page ${p.i + 1}"${p.tick ? " checked" : ""}><button class="bin" title="Delete this page" aria-label="Delete page ${p.i + 1}"><svg><use href="#i-trash"/></svg></button><span>${p.i + 1}</span></div>`).join("");
    // Small pictures are drawn only when they scroll into sight, so a long PDF opens at once.
    const fill = async (t) => {
      const p = pd.pages[+t.dataset.i], info = pd.info;
      p.thumb = p.thumb || await api.pdf_page(p.i, 150);
      if (p.thumb && info === pd.info) t.querySelector(".view-page").innerHTML = `<img src="${p.thumb}" alt="">`;
    };
    pd.seen = new IntersectionObserver((list) => list.forEach((e) => { if (e.isIntersecting) { pd.seen.unobserve(e.target); fill(e.target); } }),
      { root: $("pdfThumbs"), rootMargin: "200px 0px" });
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
    $("pdfDelete").disabled = pd.busy || pdPicked().length >= left.length;
    $("pdfSplit").disabled = pd.busy || left.length < 2;
    $("pdfSave").disabled = pd.busy || (!pd.saved && !pd.level && !pd.items.length && !Object.keys(pd.values).length && left.length === pd.pages.length);
    for (const id of ["pdfExport", "pdfExtract"]) $(id).disabled = pd.busy;
    $("pdfInfo").textContent = pd.info ? `${pd.info.name} · ${pd.info.bytes_text}` : "";
  }
  async function pdShow(i) {
    pdSelect(null);
    pd.cur = i;
    const run = ++pd.run, img = $("pdfPrev");
    img.alt = "Page " + (i + 1);
    if (pd.pages[i].thumb) img.src = pd.pages[i].thumb; else img.removeAttribute("src");
    $("pdfStage").scrollTop = $("pdfStage").scrollLeft = 0;
    pdFit(); pdPaint(); pdFields();
    const t = document.querySelector(`.thumb[data-i="${i}"]`);
    if (t) {                                  // only this list: the window itself must not jump
      const list = $("pdfThumbs"), a = t.offsetTop - list.offsetTop, b = a + t.offsetHeight;
      if (a < list.scrollTop) list.scrollTop = a - 8; else if (b > list.scrollTop + list.clientHeight) list.scrollTop = b - list.clientHeight + 8;
    }
    if (!await pdPicture() && run === pd.run) pdNote("This page cannot be shown.", true);
  }
  // The picture of the page, drawn finer when it is zoomed in.
  async function pdPicture() {
    const run = pd.run, page = pd.cur, width = Math.max(1400, Math.min(2400, Math.round($("pdfPage").clientWidth * devicePixelRatio)));
    pd.drawn = width;
    const url = await api.pdf_page(page, width);
    if (url && run === pd.run && width === pd.drawn) $("pdfPrev").src = url;
    return url;
  }

  // --- zoom: 0 fits the whole page, 1 is the real size on paper ---
  const ZOOM = [0.25, 4], REAL = 96 / 72;
  const pdZoomNow = () => pdScale() / REAL;
  function pdFit() {
    if (!pd.info) return;
    const st = $("pdfStage"), p = pd.pages[pd.cur], sw = st.clientWidth - 28, sh = st.clientHeight - 28;
    if (sw < 40 || sh < 40) return;
    const k = pd.zoom ? pd.zoom * REAL : Math.min(sw / p.w, sh / p.h);
    $("pdfPage").style.width = p.w * k + "px"; $("pdfPage").style.height = p.h * k + "px";
    document.querySelectorAll(".stamp[data-id]").forEach((el) => { const s = pdStampOf(el); if (s) pdStyle(el, s); });      // not drawn again: someone may be typing
    pdPlace();
    const now = k / REAL, text = Math.round(now * 100) + "%", bar = $("pdfZoomBar");
    bar.value = 100 * Math.log(now / ZOOM[0]) / Math.log(ZOOM[1] / ZOOM[0]); bar.setAttribute("aria-valuetext", text);
    $("pdfZoomText").textContent = text; $("pdfZoomFit").setAttribute("aria-pressed", String(!pd.zoom));
    $("pdfZoomOut").disabled = now <= ZOOM[0] * 1.001; $("pdfZoomIn").disabled = now >= ZOOM[1] * 0.999;
    clearTimeout(pd.finer);
    if (Math.min(2400, p.w * k * devicePixelRatio) > pd.drawn * 1.05) pd.finer = setTimeout(pdPicture, 200);
  }
  new ResizeObserver(pdFit).observe($("pdfStage"));
  // Zooms around a spot in the window: the mouse, the thing that is chosen, or the middle.
  function pdZoom(z, at) {
    if (!pd.info) return;
    const st = $("pdfStage"), page = $("pdfPage"), on = pdEl(pd.on), box = (on || st).getBoundingClientRect(), was = page.getBoundingClientRect();
    at = at || { x: box.left + box.width / 2, y: box.top + box.height / 2 };
    const fx = (at.x - was.left) / was.width, fy = (at.y - was.top) / was.height;
    pd.zoom = z && clampN(z, ...ZOOM);
    st.classList.toggle("zoomed", !!pd.zoom);
    pdFit();
    if (!pd.zoom) { st.scrollTop = st.scrollLeft = 0; return; }
    const now = page.getBoundingClientRect();
    st.scrollLeft += now.left + fx * now.width - at.x; st.scrollTop += now.top + fy * now.height - at.y;
  }
  $("pdfZoomIn").onclick = () => pdZoom(pdZoomNow() * 1.25);
  $("pdfZoomOut").onclick = () => pdZoom(pdZoomNow() / 1.25);
  $("pdfZoomFit").onclick = () => pdZoom(0);
  $("pdfZoomBar").oninput = (e) => pdZoom(ZOOM[0] * (ZOOM[1] / ZOOM[0]) ** (e.target.value / 100));
  // Two fingers on the trackpad, or Ctrl or Cmd with the wheel.
  $("pdfStage").addEventListener("wheel", (e) => {
    if (!pd.info || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    pdZoom(pdZoomNow() * Math.exp(-clampN(e.deltaY, -50, 50) / 100), { x: e.clientX, y: e.clientY });
  }, { passive: false });
  addEventListener("keydown", (e) => {
    $("pdfStage").classList.toggle("shifted", e.shiftKey);
    if (!(e.ctrlKey || e.metaKey) || document.body.dataset.tool !== "pdf" || !pd.info || $("pdfPad").open) return;
    const go = { "+": 1.25, "=": 1.25, "-": 0.8, "0": 0 }[e.key];
    if (go === undefined) return;
    e.preventDefault(); pdZoom(go && pdZoomNow() * go);
  });
  addEventListener("keyup", (e) => $("pdfStage").classList.toggle("shifted", e.shiftKey));

  // --- things on the page: signature, logo, text, highlights and drawings ---
  // x, y, w and h are parts of the page, so they fit any size. The y of a text is the bottom of its
  // first line of letters; its size is in points, like in the PDF.
  const FACES = { sans: "Helvetica, Arial, sans-serif", serif: "'Times New Roman', Times, serif", mono: "'Courier New', Courier, monospace" };
  const INKS = { text: { "#000000": "Black", "#1d4ed8": "Blue", "#c81e1e": "Red" }, mark: { "#ffe14d": "Yellow", "#a5f08a": "Green", "#ffb3d1": "Pink" } };
  INKS.pen = INKS.text;
  const LOOK = { text: { color: "#000000", size: 12 }, mark: { color: "#ffe14d" }, pen: { color: "#1d4ed8", size: 2 } };      // for the next one
  const SIZES = { text: [4, 144], pen: [1, 20] };
  const pdScale = () => $("pdfPage").clientWidth / pd.pages[pd.cur].w;        // points to pixels
  const faceOf = (s, size) => `${s.italic ? "italic " : ""}${s.bold ? "bold " : ""}${size}px ${FACES[s.font] || FACES.sans}`;
  const measure = document.createElement("canvas").getContext("2d");
  function rise(s) {                         // from the top of a line down to the bottom of its letters
    measure.font = faceOf(s, 100);
    const m = measure.measureText("x"), up = m.fontBoundingBoxAscent / 100, down = m.fontBoundingBoxDescent / 100;
    return (1.2 - up - down) / 2 + up;
  }
  function pdHold(s) {                       // keep it whole and on the page
    const p = pd.pages[pd.cur];
    if (s.kind === "text") { s.x = clampN(s.x, 0, 0.98); s.y = clampN(s.y, s.size * 0.7 / p.h, 1); return; }
    if (s.kind === "pen") { s.w = clampN(s.w, 0.001, 1); s.h = clampN(s.h, 0.001, 1); }
    else if (s.kind === "mark") { s.w = clampN(s.w, 0.005, 1); s.h = clampN(s.h, 0.003, 1); } else {
      s.w = clampN(s.w, 0.03, Math.min(1, s.ratio * p.h / p.w)); s.h = s.w * p.w / s.ratio / p.h;
    }
    s.x = clampN(s.x, 0, 1 - s.w); s.y = clampN(s.y, 0, Math.max(0, 1 - s.h));
  }
  function pdStyle(el, s) {
    const st = el.style, p = pd.pages[pd.cur];
    st.left = s.x * 100 + "%";
    if (s.kind === "text") {
      st.top = (s.y - rise(s) * s.size / p.h) * 100 + "%";
      st.font = faceOf(s, s.size * pdScale()); st.lineHeight = 1.2; st.color = s.color;
      return;
    }
    st.top = s.y * 100 + "%"; st.width = s.w * 100 + "%";
    if (s.kind === "mark") { st.height = s.h * 100 + "%"; st.background = s.color; }
    if (s.kind === "pen") { st.height = s.h * 100 + "%"; st.stroke = s.color; el.querySelector("path").style.strokeWidth = s.size * pdScale() + "px"; }
  }
  // The line of a drawing: through the middles, bent by the points. pdftool.py draws the same one.
  const penPath = (pts) => `M${pts[0]}` + pts.slice(1, -1).map((p, n) => `Q${p} ${(p[0] + pts[n + 2][0]) / 2},${(p[1] + pts[n + 2][1]) / 2}`).join("") + `L${pts[pts.length - 1]}`;
  const penInk = (pts) => `<svg class="ink" viewBox="0 0 1 1" preserveAspectRatio="none"><path d="${penPath(pts)}"/><path class="hit" d="${penPath(pts)}"/></svg>`;
  const NAMES = { image: "Picture", text: "Text", mark: "Highlight", pen: "Drawing" };
  function pdPaint() {
    const box = $("pdfStamps");
    box.innerHTML = "";
    for (const s of pd.items) {
      if (s.page !== null && s.page !== pd.cur) continue;
      const el = document.createElement("div");
      el.className = "stamp " + s.kind; el.dataset.id = s.id;
      const off = s.edit ? "Put the old text back" : "Remove";
      const x = `<button class="off" title="${off}" aria-label="${off}"><svg><use href="#i-x"/></svg></button>`;
      if (s.kind === "text") {
        el.innerHTML = `<div contenteditable="plaintext-only" spellcheck="false" role="textbox" aria-multiline="true" aria-label="Text"></div><button class="grab" title="Move" aria-label="Move. Use the arrow keys."><svg><use href="#i-grab"/></svg></button>${x}`;
        el.firstChild.textContent = s.text;
      } else {
        el.tabIndex = 0; el.setAttribute("role", "group");
        el.setAttribute("aria-label", NAMES[s.kind] + ". Arrow keys move it, Delete removes it.");
        el.innerHTML = (s.kind === "image" ? `<img src="${s.preview}" alt="" draggable="false">` : s.kind === "pen" ? penInk(s.pts) : "") + `<i></i>` + x;
      }
      pdStyle(el, s); box.append(el);
    }
    pdSelect(pd.on);
  }
  const pdEl = (s) => s && document.querySelector(`.stamp[data-id="${s.id}"]`);
  const pdStampOf = (el) => pd.items.find((s) => s.id === el.dataset.id);
  function pdSelect(s) {
    if (pd.on && pd.on !== s && pd.on.kind === "text" && !pd.on.edit && !pd.on.text.trim()) {      // nothing was typed
      const el = pdEl(pd.on);
      pd.items = pd.items.filter((x) => x !== pd.on);
      if (el) el.remove();
    }
    pd.on = s && pd.items.includes(s) ? s : null;
    document.querySelectorAll(".stamp").forEach((el) => el.classList.toggle("on", !!pd.on && el.dataset.id === pd.on.id));
    const kind = pd.on ? pd.on.kind : pd.mode, inks = INKS[kind], now = pd.on || LOOK[pd.mode] || {};
    $("pdfToolName").textContent = pd.on ? NAMES[kind] : pd.mode ? pd.mode[0].toUpperCase() + pd.mode.slice(1) : "Move";
    $("pdfHint").textContent = HINTS[pd.mode]; $("pdfHint").hidden = !!pd.on;
    $("pdfOpts").hidden = !pd.on && !inks;
    $("pdfColors").innerHTML = inks ? Object.entries({ ...inks, ...(inks[now.color] ? {} : { [now.color]: "Same" }) }).map(([c, name]) =>
      `<button data-c="${c}" class="${c === now.color ? "on" : ""}" style="background:${c}" title="${name}" aria-label="${name}" aria-pressed="${c === now.color}"></button>`).join("") : "";
    $("pdfSizes").hidden = !SIZES[kind];
    $("pdfSize").textContent = Math.round(now.size) || "";
    $("pdfAllRow").hidden = !pd.on || !!pd.on.edit; $("pdfAll").checked = !!pd.on && pd.on.page === null;
    pdMark();
  }
  const HINTS = { "": "Drag things to move them.", zoom: "Click to zoom in, Shift-click to zoom out.", text: "Click on the page and type.",
    edit: "Click a line to change it.", mark: "Click a line, or drag a box.", pen: "Draw on the page." };
  function pdMode(mode) {
    pd.mode = mode; $("pdfPage").dataset.mode = mode;
    $("pdfTools").querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    pdSelect(mode ? null : pd.on);
  }
  $("pdfTools").addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (b) pdMode(pd.mode === b.dataset.mode ? "" : b.dataset.mode); });

  let pdNo = 0;
  function pdPut(s) {                        // add one thing, and remember how to take it back
    s = { id: "n" + (++pdNo), page: pd.cur, ...s };
    pdHold(s); pd.items.push(s); pd.on = s;
    pd.undo.push(() => pdDrop(s));
    pdPaint();
    const el = pdEl(s), to = el && (s.kind === "text" ? el.firstChild : el);
    if (to) {
      to.focus({ preventScroll: true });
      if (s.kind === "text") { const sel = getSelection(); sel.selectAllChildren(to); sel.collapseToEnd(); }
    }
    return s;
  }
  function pdDrop(s) {
    if (!pd.items.includes(s)) return;
    pd.items = pd.items.filter((x) => x !== s);
    if (pd.on === s) pd.on = null;
    pdPaint();
    if (s.edit) pdTakeOut(s.edit.page);
  }
  function pdRemove(s) { pdDrop(s); pd.undo.push(async () => { pd.items.push(s); if (s.edit) await pdTakeOut(s.edit.page); pdPaint(); }); pdMark(); }
  function pdAdd(r, name) {
    if (!r) return;
    if (r.error) { pdNote(r.error, true); return; }
    pdMode("");
    pdPut({ kind: "image", pic: r.id, ratio: r.ratio, preview: r.preview, w: 0.3, ...(name === "Signature" ? { x: 0.6, y: 0.82 } : { x: 0.06, y: 0.04 }) });
  }
  const pdText = (s) => pdPut({ kind: "text", text: "", ...LOOK.text, font: "sans", ...s });

  // --- change text that is already there ---
  async function pdTakeOut(page) {           // tell Python which old lines are being replaced, and show the page again
    const err = await api.pdf_take_out(pd.items.filter((s) => s.edit).map((s) => [s.edit.page, ...s.edit.at]));
    pd.pages[page].thumb = null;
    if (pd.cur === page) await pdPicture();
    const t = document.querySelector(`.thumb[data-i="${page}"] img`);
    if (t) t.src = pd.pages[page].thumb = await api.pdf_page(page, 150) || t.src;
    return err;
  }
  async function pdEdit(at) {
    if (pd.wait) return;
    pd.wait = true;
    try {
      const page = pd.cur, r = await api.pdf_line(page, at.x, at.y);
      if (page !== pd.cur) return;
      if (!r) { pdNote("There is no text there. A scanned page is a picture and cannot be edited."); return; }
      if (r.error) { pdNote(r.error, true); return; }
      pdMode("");
      const s = pdPut({ kind: "text", text: r.text, x: r.x, y: r.y, size: r.size, color: r.color, font: r.font, bold: r.bold, italic: r.italic, edit: { page, at: r.at } });
      const err = await pdTakeOut(page);
      if (err) { pd.undo.pop(); pdDrop(s); pdNote(err, true); }
    } finally { pd.wait = false; }
  }

  // --- mouse and keys on the page ---
  const pdAt = (e) => { const r = $("pdfPage").getBoundingClientRect(); return { x: clampN((e.clientX - r.left) / r.width, 0, 1), y: clampN((e.clientY - r.top) / r.height, 0, 1) }; };
  function pdDrag(e, move, done) {
    const stop = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); };
    const up = (u) => { stop(); if (done) done(u); };
    addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up);
  }
  function pdDraw(e) {                       // the highlighter: drag a box, or click a line of text
    const from = pdAt(e), page = pd.cur, el = document.createElement("div"), color = LOOK.mark.color;
    const box = (p) => ({ x: Math.min(from.x, p.x), y: Math.min(from.y, p.y), w: Math.abs(p.x - from.x), h: Math.abs(p.y - from.y) });
    el.className = "stamp mark draft"; $("pdfStamps").append(el);
    pdDrag(e, (m) => pdStyle(el, { kind: "mark", color, ...box(pdAt(m)) }), async (u) => {
      el.remove();
      let b = box(pdAt(u));
      if (b.w < 0.01 && b.h < 0.01) {
        const r = await api.pdf_line(page, from.x, from.y);
        if (!r || r.error || page !== pd.cur) return;
        b = { x: r.box[0], y: r.box[1], w: r.box[2], h: r.box[3] };
      }
      pdPut({ kind: "mark", color, ...b });
      if (pd.mode === "mark") pdSelect(null);      // ready for the next one
    });
  }
  function pdPen(e) {                        // draw by hand; every line is one thing
    const r = $("pdfPage").getBoundingClientRect(), pts = [], el = document.createElement("div"), page = pd.cur;
    el.className = "stamp pen draft"; $("pdfStamps").append(el);
    const add = (m) => {
      const p = pdAt(m), last = pts[pts.length - 1];
      if (last && Math.hypot((p.x - last[0]) * r.width, (p.y - last[1]) * r.height) < 2) return;
      pts.push([p.x, p.y]);
      el.innerHTML = penInk(pts); pdStyle(el, { kind: "pen", x: 0, y: 0, w: 1, h: 1, ...LOOK.pen });
    };
    add(e);
    pdDrag(e, add, () => {
      el.remove();
      if (page !== pd.cur) return;
      const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]), x = Math.min(...xs), y = Math.min(...ys);
      const w = Math.max(Math.max(...xs) - x, 0.001), h = Math.max(Math.max(...ys) - y, 0.001);
      pdPut({ kind: "pen", ...LOOK.pen, x, y, w, h, pts: pts.map((p) => [(p[0] - x) / w, (p[1] - y) / h].map((n) => +n.toFixed(4))) });
      if (pd.mode === "pen") pdSelect(null);       // ready for the next one
    });
  }
  function pdPan(e) {                        // drag the zoomed page around
    const st = $("pdfStage"), x = st.scrollLeft, y = st.scrollTop;
    pdDrag(e, (m) => { st.scrollLeft = x + e.clientX - m.clientX; st.scrollTop = y + e.clientY - m.clientY; });
  }
  $("pdfStage").addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !pd.info) return;
    const onPage = e.target.closest("#pdfPage");
    if (pd.mode && onPage) {
      e.preventDefault();
      const at = pdAt(e);
      if (pd.mode === "mark") pdDraw(e);
      else if (pd.mode === "pen") pdPen(e);
      else if (pd.mode === "zoom") pdZoom(pdZoomNow() * (e.shiftKey || e.altKey ? 1 / 1.5 : 1.5), { x: e.clientX, y: e.clientY });
      else if (pd.mode === "edit") pdEdit(at);
      else { pdMode(""); pdText({ x: at.x, y: at.y + 4 / pd.pages[pd.cur].h }); }
      return;
    }
    const el = e.target.closest(".stamp");
    if (!el) { if (!e.target.closest("#pdfFields")) { pdSelect(null); pd.field = null; if (document.activeElement !== document.body) document.activeElement.blur(); if (onPage && pd.zoom) { e.preventDefault(); pdPan(e); } } return; }
    const s = pdStampOf(el);
    if (!s || e.target.closest(".off")) return;
    const typing = s.kind === "text" && !e.target.closest(".grab");
    if (typing && pd.on === s) return;       // a click in the text puts the cursor there
    e.preventDefault();
    pdSelect(s);
    const rc = $("pdfPage").getBoundingClientRect(), was = { ...s }, grow = e.target.tagName === "I";
    let moved = false;
    pdDrag(e, (m) => {
      const dx = (m.clientX - e.clientX) / rc.width, dy = (m.clientY - e.clientY) / rc.height;
      if (!moved && Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) < 3) return;
      moved = true;
      if (!grow) { s.x = was.x + dx; s.y = was.y + dy; }
      else if (s.kind !== "image") { s.w = Math.min(was.w + dx, 1 - s.x); s.h = Math.min(was.h + dy, 1 - s.y); }
      else s.w = Math.min(was.w + dx, 1 - s.x, (1 - s.y) * s.ratio * rc.height / rc.width);
      pdHold(s);
      const now = pdEl(s);
      if (now) pdStyle(now, s);
    }, () => { const now = pdEl(s); if (now) (typing && !moved ? now.firstChild : s.kind === "text" ? now.querySelector(".grab") : now).focus({ preventScroll: true }); });
  });
  $("pdfStamps").addEventListener("focusin", (e) => { const el = e.target.closest(".stamp"), s = el && pdStampOf(el); if (s && s !== pd.on) pdSelect(s); if (s) pd.field = null; });
  $("pdfStamps").addEventListener("input", (e) => { const s = pdStampOf(e.target.closest(".stamp")); if (s) { s.text = e.target.innerText.replace(/\r/g, "").replace(/\n$/, ""); pdMark(); } });
  $("pdfStamps").addEventListener("click", (e) => { const b = e.target.closest(".off"); if (b) pdRemove(pdStampOf(b.closest(".stamp"))); });
  $("pdfStamps").addEventListener("keydown", (e) => {
    const s = pd.on, step = e.shiftKey ? 0.05 : 0.01, go = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!s || e.target.classList.contains("off")) return;
    if (e.target.isContentEditable) { if (e.key === "Escape") { e.target.blur(); pdSelect(null); } return; }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); pdRemove(s); return; }
    if (go) { s.x += go[0] * step; s.y += go[1] * step; }
    else if ((e.key === "+" || e.key === "-") && s.kind === "image") s.w += e.key === "+" ? 0.02 : -0.02;
    else return;
    e.preventDefault(); pdHold(s); pdStyle(pdEl(s), s);
  });
  // These buttons must not take the cursor out of the text or the box that is being filled in.
  for (const id of ["pdfColors", "pdfSizes", "pdfStash"]) $(id).addEventListener("pointerdown", (e) => e.preventDefault());
  $("pdfColors").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const kind = pd.on ? pd.on.kind : pd.mode;
    if (!pd.on || !pd.on.edit) LOOK[kind].color = b.dataset.c;
    if (pd.on) { pd.on.color = b.dataset.c; pdStyle(pdEl(pd.on), pd.on); }
    pdSelect(pd.on);
  });
  $("pdfSizes").addEventListener("click", (e) => {
    const b = e.target.closest("button"), s = pd.on || LOOK[pd.mode], kind = pd.on ? s.kind : pd.mode;
    if (!b || !s) return;
    s.size = clampN(Math.round(s.size) + +b.dataset.step, ...SIZES[kind]);
    if (pd.on) { if (!s.edit) LOOK[kind].size = s.size; pdHold(s); pdStyle(pdEl(s), s); }
    pdSelect(pd.on);
  });
  $("pdfAll").onchange = (e) => { if (pd.on) { pd.on.page = e.target.checked ? null : pd.cur; pdPaint(); } };
  $("pdfLogo").onclick = async () => pdAdd(await api.pdf_logo(), "Logo");

  // Everything on the pages, the way Python wants it.
  const PLAIN = /^[\n\x20-\x7e\u00a0-\u00ff\u20ac\u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152\u017d\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153\u017e\u0178]*$/;
  async function pdOut() {
    const out = [];
    for (const s of pd.items) {
      const { kind, page, x, y, w, h, color, size, pts } = s;
      if (kind === "image") out.push({ kind, id: s.pic, page, x, y, w });
      else if (kind === "mark") out.push({ kind, page, x, y, w, h, color });
      else if (kind === "pen") out.push({ kind, page, x, y, w, h, color, size, pts });
      else if (!s.text.trim()) continue;
      else if (PLAIN.test(s.text)) out.push({ kind, page, x, y, color, size: s.size, text: s.text, font: s.font, bold: !!s.bold, italic: !!s.italic });
      else {                                 // other alphabets: the PDF's own fonts lack them, so they go in as a picture
        const c = document.createElement("canvas"), g = c.getContext("2d"), k = 4, lines = s.text.split("\n"), p = pd.pages[page === null ? pd.cur : page];
        g.font = faceOf(s, s.size * k);
        c.width = Math.ceil(Math.max(...lines.map((l) => g.measureText(l).width)) + s.size * k * 0.4); c.height = Math.ceil(lines.length * s.size * 1.2 * k + s.size * k * 0.4);
        g.font = faceOf(s, s.size * k); g.fillStyle = color;
        lines.forEach((l, n) => g.fillText(l, 0, (n * 1.2 + rise(s)) * s.size * k));
        const r = await api.pdf_sign(c.toDataURL("image/png"), false);
        if (r.error) throw new Error(r.error);
        out.push({ kind: "image", id: r.id, page, x, y: y - rise(s) * s.size / p.h, w: c.width / k / p.w });
      }
    }
    return out;
  }

  // --- forms ---
  async function pdFields() {
    const p = pd.pages[pd.cur], info = pd.info;
    pd.field = null; $("pdfFields").innerHTML = "";
    p.fields = p.fields || await api.pdf_fields(p.i);
    if (info !== pd.info || pd.cur !== p.i) return;
    $("pdfFields").innerHTML = p.fields.map((f, n) => {
      const v = pdValue(f), label = esc(f.tip || f.name);
      if (f.kind === "check" || f.kind === "radio") return `<input type="checkbox" data-n="${n}" class="${f.kind === "radio" ? "round" : ""}" title="${label}" aria-label="${label}"${v === f.on ? " checked" : ""}>`;
      if (f.kind === "choice") return `<select data-n="${n}" title="${label}" aria-label="${label}"><option value=""></option>${f.options.map(([k, t]) => `<option value="${esc(k)}"${v === k || v === t ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
      return f.lines ? `<textarea data-n="${n}" title="${label}" aria-label="${label}">${esc(v)}</textarea>`
        : `<input data-n="${n}" title="${label}" aria-label="${label}" value="${esc(v)}"${f.max ? ` maxlength="${f.max}"` : ""}>`;
    }).join("");
    pdPlace();
  }
  const pdValue = (f) => f.name in pd.values ? pd.values[f.name] : f.value;
  function pdPlace() {
    const p = pd.info && pd.pages[pd.cur], k = p ? pdScale() : 1;
    for (const el of $("pdfFields").children) {
      const f = p.fields[el.dataset.n], [x, y, w, h] = f.box;
      Object.assign(el.style, { left: x * 100 + "%", top: y * 100 + "%", width: w * 100 + "%", height: h * 100 + "%",
        fontSize: Math.max(5, Math.min(11, f.lines ? 11 : h * p.h * 0.68) * k) + "px" });
    }
  }
  function pdSetValue(f, v) {
    pd.values[f.name] = v;
    for (const el of $("pdfFields").children) {          // the same box can be on a page more than once
      const o = pd.pages[pd.cur].fields[el.dataset.n];
      if (o.name !== f.name) continue;
      if (el.type === "checkbox") el.checked = v === o.on; else if (el.value !== v) el.value = v;
    }
    pdMark();
  }
  $("pdfFields").addEventListener("input", (e) => {
    const f = pd.pages[pd.cur].fields[e.target.dataset.n];
    pdSetValue(f, e.target.type === "checkbox" ? (e.target.checked || f.kind === "radio" ? f.on : "/Off") : e.target.value);
  });
  $("pdfFields").addEventListener("focusin", (e) => { pdSelect(null); pd.field = e.target.type === "checkbox" || e.target.tagName === "SELECT" ? null : e.target; });

  // --- saved details in the PDF ---
  // Made-up details that come with the practice form, for someone who has saved nothing yet.
  const SAMPLE = { name: "Sample", items: Object.entries({ Name: "Maria Exemplo", "First name": "Maria", "Last name": "Exemplo", Birthday: "01/01/1990", Phone: "+000 000 000 000", Email: "maria@example.com",
    Address: "Rua do Exemplo 1", Postcode: "0000-000", City: "Lisboa", Country: "Portugal", Company: "Exemplo Lda", "Tax number": "000000000", Website: "www.example.com", Blog: "blog.example.com" }).map(([label, value]) => ({ label, value })) };
  const pdWho = () => pd.sampleWho ? SAMPLE : st.profiles[st.cur] || { name: "", items: [] };
  function pdPills() {
    const items = pdWho().items, have = items.filter((i) => i.value.trim());
    $("pdfWho").innerHTML = st.profiles.map((p, n) => `<option value="${n}"${!pd.sampleWho && n === st.cur ? " selected" : ""}>${esc(p.name || "Unnamed")}</option>`).join("") +
      (pd.info && pd.info.sample ? `<option value="sample"${pd.sampleWho ? " selected" : ""}>Sample</option>` : "");
    $("pdfFill").hidden = !pd.info || !pd.info.form;
    $("pdfStash").innerHTML = have.map((i) => `<button class="pill" ${pd.sampleWho ? "" : 'translate="no"'} data-n="${items.indexOf(i)}" title="${esc(i.value)}">${esc(i.label || i.value.slice(0, 18))}</button>`).join("")
      || `<button class="pill" data-go title="Open Stash and save your name, phone, address and more">Add details</button>`;
  }
  $("pdfStash").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if ("go" in b.dataset) { setTool("stash"); return; }
    const v = pdWho().items[b.dataset.n].value, active = document.activeElement;
    if (pd.field && pd.field.isConnected) pdSetValue(pd.pages[pd.cur].fields[pd.field.dataset.n], pd.field.tagName === "TEXTAREA" ? v : v.replace(/\s*\n\s*/g, ", "));
    else if (active && active.isContentEditable && active.closest(".stamp")) document.execCommand("insertText", false, v);
    else if (pd.info) { pdMode(""); pdText({ text: v, x: 0.1, y: 0.1 }); }
  });
  // Which saved detail belongs in a box, going by the name of the box (English and Portuguese).
  const words = (t) => " " + t.replace(/([a-z])([A-Z])/g, "$1 $2").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim() + " ";
  const KINDS = [["email", / (e ?mail|correio eletronico) /], ["blog", / blog /], ["website", / (website|web site|web page|homepage|url|site) /],
    ["birth", / (birthday|birth ?date|date of birth|dob|data (de )?nascimento|nascimento) /], ["tax", / (nif|nipc|vat|tax (number|no|id)|contribuinte|numero fiscal) /],
    ["phone", / (tele)?phone | (tel|telef|telefone|telemovel|mobile|cell|cellphone|contact number) /], ["postcode", / (post ?code|postal code|zip|zip code|codigo postal) /],
    ["city", / (city|town|cidade|localidade) /], ["country", / (country|pais) /], ["address", / (address|morada|endereco|street) /],
    ["first", / (first ?name|given name|forename|primeiro nome|nome proprio) /], ["last", / (last ?name|surname|family name|apelido|sobrenome) /], ["name", / (name|nome|full ?name) /]];
  const FIRM = / (company|empresa|business|organi[sz]ation|organizacao|employer) /;
  // Boxes about someone or something else stay empty.
  const NOT_MINE = / (bank|banco|user|username|account|father|mother|pai|mae|spouse|conjuge|child|filho|emergency|emergencia|middle|file|area code|country code|line 2|address 2|contact (name|person)|(place|city|town|country|local) (of birth|de nascimento)|birth ?place|naturalidade) /;
  function kindOf(t) {
    if (NOT_MINE.test(t)) return null;
    const kind = (KINDS.find(([, re]) => re.test(t)) || [null])[0];
    return FIRM.test(t) ? (!kind || kind === "name" ? "company" : null) : kind;      // not my own e-mail in "company e-mail"
  }
  function pdMatch(f, items) {
    // "form.page.address.f1_07" is a box called f1_07: the groups around it only say whose it is.
    const at = words(f.name.split(".").pop() + " " + f.tip), have = items.filter((i) => i.value.trim() && i.label.trim());
    const own = have.filter((i) => !kindOf(words(i.label)) && at.includes(words(i.label))).sort((a, b) => b.label.length - a.label.length)[0];
    if (own) return own.value;
    const of = (k) => (have.find((i) => kindOf(words(i.label)) === k) || {}).value, kind = kindOf(words(f.tip)) || kindOf(at);
    if (!kind || NOT_MINE.test(words(f.name + " " + f.tip))) return null;
    return of(kind) || (kind === "name" && of("first") && of("last") ? of("first") + " " + of("last") : null);
  }
  // Fills the empty boxes, and the ones filled from another profile. What the user typed stays.
  async function pdFill() {
    const info = pd.info, who = pdWho(), before = { ...pd.values }, was = { ...pd.filled };
    if (!info || !info.form) return;
    if (!who.items.some((i) => i.value.trim())) { pdNote(`${who.name || "This profile"} is empty. Add the details in Stash first.`); return; }
    let n = 0, cleared = 0, cut = 0;
    for (const p of pdLeft()) p.fields = p.fields || await api.pdf_fields(p.i);
    if (info !== pd.info) return;
    const done = new Set();
    for (const f of pdLeft().flatMap((p) => p.fields)) {
      if (done.has(f.name) || (f.kind !== "text" && f.kind !== "choice")) continue;
      done.add(f.name);
      const now = pdValue(f), mine = f.name in pd.filled && pd.filled[f.name] === now;
      if (now.trim() && !mine) continue;
      let v = pdMatch(f, who.items);
      if (v && f.kind === "choice") { const o = f.options.find(([k, t]) => words(t) === words(v) || words(k) === words(v)); v = o ? o[0] : null; }
      if (v) {
        const first = v.split("\n")[0].trim();
        v = f.lines ? v : v.replace(/\s*\n\s*/g, ", ");
        if (f.max && v.length > f.max) { cut++; v = first.slice(0, f.max); }
        pdSetValue(f, v); pd.filled[f.name] = v; n++;
      }
      else if (mine) { pdSetValue(f, ""); delete pd.filled[f.name]; cleared++; }
    }
    if (n || cleared) { pd.undo.push(() => { pd.values = before; pd.filled = was; pdFields(); }); pdMark(); }
    pdNote(n ? `Filled ${n} ${n === 1 ? "box" : "boxes"} with ${who.name || "this profile"}. ${cut ? `${cut} ${cut === 1 ? "is" : "are"} too long for the box and got cut. ` : ""}Check them before you save.` : "No empty box matches this profile. Click a box, then a detail.");
  }
  $("pdfFill").onclick = pdFill;
  $("pdfWho").onchange = (e) => {
    pd.sampleWho = e.target.value === "sample";
    if (!pd.sampleWho) { st.cur = +e.target.value; stPaint(); stSave(); }
    pdPills(); pdFill();
  };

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
  async function pdSample() {
    if (!pdMayReplace()) return;
    if (pd.info && (pd.items.length || Object.keys(pd.values).length) && !confirm(tr("Open the practice form? Changes to the open PDF that you did not save are lost."))) return;
    setTool("pdf"); await stLoad(); pdLoad(await api.pdf_sample());
  }
  $("pdfSample").onclick = pdSample;
  $("stashTry").onclick = async () => { const had = pd.info; await pdSample(); if (pd.info !== had) pdFill(); };
  $("pdfOpen").onclick = async () => { if (pdMayReplace()) pdLoad(await api.pdf_open_dialog()); };
  function pdfDropped(items) {
    const f = (items || []).find((i) => !i.is_folder);
    if (!pdMayReplace()) return;
    if (!f) { pdNote("Drop a PDF here.", true); return; }
    api.pdf_open(f.path).then(pdLoad);
  }
  function pdLeaveOut(go) {
    if (go.length >= pdLeft().length) return;
    const at = pd.cur;
    go.forEach((p) => { p.gone = true; p.tick = false; });
    pd.undo.push(() => { go.forEach((p) => { p.gone = false; }); pdThumbs(); pdShow(go[0].i); });
    pd.on = null;
    const left = pdLeft();
    pdThumbs(); pdShow((left.find((p) => p.i >= at) || left[left.length - 1]).i);
  }
  $("pdfThumbs").addEventListener("click", (e) => { const b = e.target.closest(".bin"); if (b) pdLeaveOut([pd.pages[+b.parentNode.dataset.i]]); });
  $("pdfThumbs").addEventListener("click", (e) => { const b = e.target.closest(".view-page"); if (b) { pd.on = null; pdShow(+b.parentNode.dataset.i); } });
  $("pdfThumbs").addEventListener("change", (e) => { pd.pages[+e.target.closest(".thumb").dataset.i].tick = e.target.checked; pdMark(); });
  $("pdfDelete").onclick = () => pdLeaveOut(pdPicked());
  $("pdfUndo").onclick = () => { const back = pd.undo.pop(); if (back) back(); pdMark(); };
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
    pd.busy = true; $("pdfSteps").disabled = $("pdfTools").disabled = true; btn.textContent = "Saving…"; pdNote(""); pdMark();
    try {
      const r = await api.pdf_save({ what, pages: pages.map((p) => p.i), level: pd.level || null, items: await pdOut(), values: pd.values });
      if (r.error) pdNote(r.error, true);
      else if (r.cancelled) pdNote("");
      else if (r.original) {
        pd.saved = true;
        pdNote(`Saved in ${r.name} · ${r.after_text}`, false, r.path);
        const b = document.createElement("button");
        b.className = "link-btn"; b.textContent = "Restore"; b.title = "Put the original back, as it was when you opened it";
        b.onclick = async () => { const err = await api.pdf_restore(); if (!err) pd.saved = false; pdNote(err || "The original is back. Your changes are still open here."); pdMark(); };
        $("pdfNote").append(b);
      } else if (r.same) pdNote("This PDF is already as small as it gets. Nothing was saved.");
      else if (what === "split") pdNote(`Saved ${plural(r.count, "PDF")} in ${r.name}.`, false, r.path);
      else pdNote(`Saved ${r.name} · ${what === "export" ? r.before_text + " → " : ""}${r.after_text}`, false, r.path);
    } catch (e) { pdNote("The PDF could not be saved. Your changes are still here, so you can try again.", true); }
    finally { pd.busy = false; $("pdfSteps").disabled = $("pdfTools").disabled = false; btn.textContent = name; pdMark(); }
  }
  $("pdfSave").onclick = () => pdSave("save", pdLeft(), $("pdfSave"));
  $("pdfExport").onclick = () => pdSave("export", pdLeft(), $("pdfExport"));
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

  // ---------- chat: the team chat page of Digimo Mail, in a frame ----------
  // The page gets the app's own limited token by message, only after it says it is ready, and only at its own address.
  let chFrame = null, chWho = null, chTimer = 0, chTry = 0;
  const chDark = () => getComputedStyle(root).colorScheme === "dark";
  function setMode(m) {
    body.dataset.mode = m;
    document.querySelectorAll(".dock-btn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === m)));
    $("barWho").hidden = $("barOut").hidden = m !== "chat" || !chWho;
    if (m === "chat" && !chWho && !chTimer) chOpen();
    if (m === "chat" && chFrame) chFrame.focus();
  }
  function chCard(o) {       // the card in the middle: sign in, or the code to compare
    $("chatIn").hidden = false;
    $("chatLoad").hidden = true;
    $("chatText").textContent = o.text;
    $("chatCode").textContent = o.code || "";
    $("chatCode").hidden = !o.code;
    $("chatErr").textContent = o.error || "";
    $("chatErr").hidden = !o.error;
    $("chatCancel").hidden = !o.code;
    $("chatGo").textContent = o.code ? "Open browser again" : "Sign in with Digimo Mail";
    $("chatGo").disabled = false;
  }
  const chAsk = (error) => chCard({ text: "Write with your team here. Your browser opens so you can sign in.", error });
  function chClose() {
    if (chFrame) chFrame.remove();
    chFrame = chWho = null;
    $("chatN").hidden = true;
    $("barWho").hidden = $("barOut").hidden = true;
  }
  async function chOpen() {
    chClose();
    const who = await api.account_state();
    if (!who) return chAsk();
    chWho = who;
    $("chatIn").hidden = true;
    $("chatLoad").hidden = false;
    $("chatLoad").textContent = "Loading chat…";
    $("barWho").textContent = who.name;
    chFrame = document.createElement("iframe");
    chFrame.title = "Team chat";
    chFrame.className = "wait";
    // no way to replace the app's own window, and no microphone or camera
    chFrame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads");
    chFrame.setAttribute("allow", "clipboard-write; autoplay");
    chFrame.src = who.server + "/toolbox/chat";
    $("chat").appendChild(chFrame);
    const mine = chFrame;
    setTimeout(() => { if (mine === chFrame && mine.classList.contains("wait")) $("chatLoad").textContent = "The chat does not open. Check your internet connection. It keeps trying."; }, 15000);
    setMode(body.dataset.mode);
  }
  const chSend = () => { if (chFrame) chFrame.contentWindow.postMessage({ type: "digimo-toolbox", token: chWho.token, dark: chDark(), lang: document.documentElement.lang === "en" ? "en" : "pt" }, new URL(chWho.server).origin); };
  addEventListener("message", (e) => {
    if (!chFrame || e.source !== chFrame.contentWindow || e.origin !== new URL(chWho.server).origin || !e.data || e.data.type !== "digimo-chat") return;
    if (e.data.ready) { chSend(); chFrame.classList.remove("wait"); $("chatLoad").hidden = true; }
    if (Number.isInteger(e.data.unread)) { $("chatN").textContent = e.data.unread > 99 ? "99+" : e.data.unread; $("chatN").hidden = e.data.unread < 1; }
    if (e.data.expired) { chClose(); api.account_sign_out(); chAsk("You were signed out. Sign in again."); }
  });
  new MutationObserver(chSend).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", chSend);
  function chStop() { clearTimeout(chTimer); chTimer = 0; chTry++; }
  async function chSignIn() {
    $("chatGo").disabled = true;
    const r = await api.account_sign_in();
    if (r.error) return chAsk(r.error);
    chCard({ text: "Your browser is open. Sign in there, check that it shows this code, and click Connect.", code: r.code });
    const mine = ++chTry;
    const again = async () => {
      const c = await api.account_check();
      if (mine !== chTry) return;
      if (c.state === "waiting") { chTimer = setTimeout(again, 2000); return; }
      chTimer = 0;
      if (c.state === "connected") return chOpen();
      chAsk(c.state === "denied" ? "You chose Cancel in the browser." : c.error || "The code is too old. Try again.");
    };
    chTimer = setTimeout(again, 2000);
  }
  $("chatGo").onclick = () => (chTimer ? api.account_open_browser() : chSignIn());
  $("chatCancel").onclick = () => { chStop(); api.account_cancel(); chAsk(); };
  $("barOut").onclick = async () => {
    chClose();
    const heard = await api.account_sign_out();
    chAsk(heard ? "" : "Signed out here. Digimo Mail did not answer, so this computer may still be in its list.");
  };
  document.querySelector(".dock-tabs").addEventListener("click", (e) => { const b = e.target.closest(".dock-btn"); if (b) setMode(b.dataset.mode); });

  // ---------- Pulse: the computer, its drives, cleaning ----------
  const pulse = { part: "computer", computer: null, drives: null, speeds: new Map(), testing: null, timer: null, twins: false, found: null, ticked: new Set(), busy: false };
  const plMac = /Mac/.test(navigator.platform);
  const plBin = plMac ? "Trash" : "Recycle Bin";
  function plNote(text, bad) { const n = $("plNote"); n.textContent = text || ""; n.hidden = !text; n.classList.toggle("bad", !!bad); }
  const plFill = (el, html) => { el.innerHTML = html; el.setAttribute("aria-busy", "false"); };
  // "Apple M4 · 10 cores": the name stays as it is, our own words follow the language
  const plParts = (v) => v.split(" · ").map((t) => [t, /^\d+ (cores|cycles|of \d+ slots)$|^\d+% charged$/.test(t)]);
  async function plShow() {
    if (!api || !api.pulse_computer) return;
    for (const b of $("plPart").children) { const on = b.dataset.p === pulse.part; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    for (const [p, id] of [["computer", "plComputer"], ["drives", "plDrives"], ["clean", "plClean"]]) $(id).hidden = p !== pulse.part;
    for (const el of document.querySelectorAll(".view-pulse [data-for]")) el.hidden = el.dataset.for !== pulse.part;
    if (pulse.part === "computer" && !pulse.computer) {
      plFill($("plComputer"), `<p class="empty">Reading…</p>`);
      pulse.computer = await api.pulse_computer();
      plFill($("plComputer"), pulse.computer.groups.map((g) => `<div class="card pl-card"><h2>${esc(g.title)}</h2><dl>` +
        g.rows.map(([k, v]) => `<div${k === "Problem" ? ' class="bad-text"' : ""}><dt>${esc(k)}</dt><dd>${plParts(v).map(([t, own]) => `<span${own ? "" : ' translate="no"'}>${esc(t)}</span>`).join(" · ")}</dd></div>`).join("") + `</dl></div>`).join("") +
        `<div class="card pl-card"><h2>Downloads</h2><div class="pills">` + pulse.computer.links.map((n) => `<button class="pill" data-link="${esc(n)}">${esc(n)}</button>`).join("") + `</div></div>`);
      $("plCopy").disabled = false;
    }
    if (pulse.part === "drives" && !pulse.drives) plDrives();
    if (pulse.part === "clean") plPaint();
  }
  async function plDrives() {
    if (!pulse.drives) plFill($("plDrives"), `<p class="empty">Reading…</p>`);
    pulse.drives = await api.pulse_drives();
    plPaintDrives();
  }
  const PL_HEALTH = { good: ["Good", "ok"], watch: ["Watch", "warn"], bad: ["Failing", "bad"], "": ["Unknown", ""] };
  const PL_WHY = { good: "The drive reports no problems.", watch: "The drive reports wear or errors. Keep a copy of your files.",
    bad: "The drive reports that it is failing. Copy your files to another drive now.", "": "This drive does not tell its health. Many drives in a USB box do not." };
  function plPaintDrives() {
    plFill($("plDrives"), pulse.drives.map((d, n) => {
      const [word, tone] = PL_HEALTH[d.health], full = d.used / d.total, sp = pulse.speeds.get(d.path);
      const facts = [d.kind, d.temperature ? d.temperature + " °C" : "", d.wear != null ? `${d.wear}% worn` : "", d.hours ? `${d.hours} hours` : "", d.errors ? `${d.errors} errors` : ""].filter(Boolean);
      return `<div class="card pl-card pl-drive"><div class="pl-head"><svg><use href="#i-drive"/></svg><h2 ${d.name === "Main drive" ? "" : 'translate="no"'}>${esc(d.name)}</h2><span class="muted" translate="no">${esc(d.model)}</span>` +
        `<span class="pl-health ${tone}" title="${PL_WHY[d.health]}">${word}</span></div>` +
        `<div class="cap-bar"><span class="${full > .9 ? "cap-add over" : "cap-add"}" style="width:${full * 100}%"></span></div>` +
        `<div class="pl-line"><span>${bytes(d.free)} free of ${bytes(d.total)}</span></div>` +
        (d.health === "watch" || d.health === "bad" ? `<p class="bad-text">${PL_WHY[d.health]}</p>` : "") +
        `<div class="pl-line"><span class="muted">${facts.map((f) => `<span>${esc(f)}</span>`).join(" · ")}</span>` +
        (sp ? `<span class="pl-speed"><span>Write</span> <b>${bytes(sp.write)}/s</b> <span>Read</span> <b>${bytes(sp.read)}/s</b></span>` : "") +
        `<button class="btn" data-speed="${n}"${pulse.testing !== null ? " disabled" : ""} title="Write and read one temporary file, about 6 seconds">${pulse.testing === n ? "Testing…" : "Speed"}</button></div></div>`;
    }).join("") || `<p class="empty">Empty</p>`);
  }
  $("plPart").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { pulse.part = b.dataset.p; plNote(""); plShow(); } });
  $("plComputer").addEventListener("click", (e) => { const b = e.target.closest("[data-link]"); if (b) api.pulse_link(b.dataset.link); });
  $("plCopy").onclick = async () => {
    const bad = await api.copy_text(pulse.computer.groups.map((g) => tr(g.title) + "\n" + g.rows.map(([k, v]) => `${tr(k)}: ${plParts(v).map(([t, own]) => own ? tr(t) : t).join(" · ")}`).join("\n")).join("\n\n"));
    plNote(bad ? "Not copied: " + bad : "Copied.", !!bad);
  };
  $("plAgain").onclick = () => { plNote(""); plDrives(); };
  $("plDrives").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-speed]");
    if (!b || pulse.testing !== null) return;
    pulse.testing = +b.dataset.speed; plNote(""); plPaintDrives();
    const d = pulse.drives[pulse.testing], r = await api.pulse_speed(d.path);
    pulse.testing = null;
    if (r.error) plNote(r.error, true); else pulse.speeds.set(d.path, r);
    plPaintDrives();
  });

  // cleaning: search first, tick, then move to the Trash. Nothing is ticked by itself.
  const PL_JUNK = { Caches: "Copies that programs keep to be faster. They make them again.", Logs: "Reports of programs.", Temporary: "Leftovers of programs." };
  function plPaint() {
    const f = pulse.found, box = $("plResult");
    if (!f) plFill(box, "");
    else if (!f.length) plFill(box, `<div class="card pl-card"><p class="empty">${pulse.twins ? "No duplicates found." : "Nothing to clean."}</p></div>`);
    else if (!pulse.twins) plFill(box, `<ul class="card pl-list">` + f.map((k) => `<li><label><input type="checkbox" data-k="${esc(k.name)}"${pulse.ticked.has(k.name) ? " checked" : ""}><b>${esc(k.name)}</b><span class="muted">${PL_JUNK[k.name] || ""}</span><span class="num">${bytes(k.bytes)}</span></label></li>`).join("") + `</ul>`);
    else plFill(box, f.map((g) => `<ul class="card pl-list"><li class="pl-group"><b translate="no">${esc(g.files[0].path.split(/[\\/]/).pop())}</b><span class="num">${bytes(g.bytes)}</span></li>` +
      g.files.map((x) => `<li><label><input type="checkbox" data-k="${esc(x.path)}"${pulse.ticked.has(x.path) ? " checked" : ""}><span class="pl-path" translate="no" title="${esc(x.path)}">&lrm;${esc(x.path)}</span><span class="muted">${new Date(x.mtime * 1000).toLocaleDateString("en-CA")}</span></label>` +
        `<button class="icon-btn" data-see="${esc(x.path)}" title="Show in folder" aria-label="Show in folder"><svg><use href="#i-open"/></svg></button></li>`).join("") + `</ul>`).join(""));
    $("plExtra").hidden = pulse.part !== "clean" || !pulse.twins || !f || !f.length;
    plSum();
  }
  function plSum() {
    const f = pulse.found || [];
    let size = 0;
    if (pulse.twins) for (const g of f) for (const x of g.files) size += pulse.ticked.has(x.path) ? g.bytes : 0;
    else for (const k of f) size += pulse.ticked.has(k.name) ? k.bytes : 0;
    pulse.size = size;
    $("plSum").textContent = pulse.ticked.size ? bytes(size) + " chosen" : "Nothing is deleted for good. You can put it back.";
    $("plGo").disabled = !pulse.ticked.size || pulse.busy;
    $("plGo").querySelector("span").textContent = plBin;
  }
  function plBusy(on) {
    pulse.busy = on;
    $("plScan").disabled = $("plTwins").disabled = on;
    plSum();
  }
  function plSearch(twins) {
    pulse.twins = twins; pulse.found = null; pulse.ticked.clear(); plNote(""); plPaint(); plBusy(true);
    $("plRun").hidden = false;
    clearInterval(pulse.timer);
    pulse.timer = setInterval(async () => {
      const s = await api.pulse_status();
      if (!s) return;
      $("plRunText").textContent = `${plural(s.files, "file")} · ${bytes(s.bytes)}`;
      if (!s.done || !pulse.timer) return;
      clearInterval(pulse.timer); pulse.timer = null;
      $("plRun").hidden = true;
      if (s.error) plNote(s.error, s.error !== "Stopped");
      else { pulse.found = s.found; if (s.more) plNote(`Showing the 200 biggest. ${s.more} more are smaller.`); }
      plBusy(false); plPaint();
    }, 250);
  }
  $("plScan").onclick = async () => { await api.pulse_scan(); plSearch(false); };
  $("plTwins").onclick = async () => {
    const r = await api.pulse_twins();
    if (r && r.error) plNote(r.error, true); else if (r) plSearch(true);
  };
  $("plStop").onclick = () => api.pulse_stop();
  $("plExtra").onclick = () => { pulse.ticked = new Set(pulse.found.flatMap((g) => g.files.slice(1).map((x) => x.path))); plPaint(); };
  $("plResult").addEventListener("change", (e) => {
    const k = e.target.dataset.k;
    if (e.target.checked) pulse.ticked.add(k); else pulse.ticked.delete(k);
    const g = pulse.twins && pulse.found.find((x) => x.files.some((y) => y.path === k));
    if (g && g.files.every((x) => pulse.ticked.has(x.path))) { pulse.ticked.delete(k); e.target.checked = false; plNote("One copy always stays."); } else plNote("");
    plSum();
  });
  $("plResult").addEventListener("click", (e) => { const b = e.target.closest("[data-see]"); if (b) api.reveal(b.dataset.see); });
  $("plGo").onclick = async () => {
    if (!confirm(tr(`Move ${bytes(pulse.size)} to the ${plBin}? You can put it back from there.`))) return;
    plBusy(true); plNote("Moving…");
    const r = await (pulse.twins ? api.pulse_clean_twins : api.pulse_clean)([...pulse.ticked]);
    const s = await api.pulse_status();
    pulse.found = s && s.found; pulse.ticked.clear(); pulse.drives = null;
    plBusy(false); plPaint();
    plNote([`Moved ${bytes(r.bytes)} to the ${plBin}.`, r.moved ? "Empty it to get the space back." : "", r.kept ? `${plural(r.kept, "file")} stayed, because a program uses them or they changed.` : ""].filter(Boolean).join(" "), !!r.kept);
  };

  // ---------- language ----------
  function showLang(code) {
    setLang(code);
    chSend();                                               // the chat page changes its language too
    for (const b of $("langs").children) b.setAttribute("aria-pressed", String(b.dataset.lang === code));
  }
  $("langs").addEventListener("click", async (e) => { const b = e.target.closest("[data-lang]"); if (b && api) showLang(await api.set_language(b.dataset.lang)); });

  // ---------- connect to Python (or a demo when opened in a browser) ----------
  function ready(a) {
    api = a;
    Promise.resolve(a.version()).then((v) => { $("ver").textContent = /^[0-9]/.test(v) ? "v" + v : v; });
    setTool(localStorage.getItem("bm-tool") || "move");
    Promise.resolve(a.language(navigator.language)).then(showLang);
  }
  setTool(localStorage.getItem("bm-tool") || "move");
  if (window.pywebview && window.pywebview.api) ready(window.pywebview.api);
  else window.addEventListener("pywebviewready", () => ready(window.pywebview.api));
  if (location.search.includes("demo") && window.BigMoveDemo) ready(window.__demoApi = window.BigMoveDemo());
})();
