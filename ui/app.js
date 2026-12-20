/* BigMove window logic. Python does the copying; this file only shows it. */
(() => {
  const $ = (id) => document.getElementById(id);
  const body = document.body;
  const root = document.documentElement;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const state = { src: null, dst: null, info: null, timer: null, speeds: [], peak: 0,
                  lastRecentKey: "", lastDone: 0, packetClock: 0, lastFrame: 0 };
  let api = null;
  let fig = null;                                   // the transfer figure (flowfig.js)
  let land = null;                                  // the landing strip (landing.js)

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

  // ---------- theme: Auto (follows the computer) / Light / Dark ----------
  // Nothing saved yet = Dark. Auto with no answer from the computer = Dark too (see style.css).
  function setTheme(t) {
    if (!["auto", "light", "dark"].includes(t)) t = "dark";
    root.dataset.theme = t;
    document.querySelectorAll("[data-theme-set]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.themeSet === t)));
    localStorage.setItem("bm-theme", t);
    drawChart();
  }
  document.querySelectorAll("[data-theme-set]").forEach((b) => { b.onclick = () => setTheme(b.dataset.themeSet); });
  setTheme(localStorage.getItem("bm-theme") || "dark");

  // ---------- side panel: close + resize ----------
  function setPanel(open) {
    body.classList.toggle("panel-closed", !open);
    $("panelToggle").setAttribute("aria-expanded", String(open));
    localStorage.setItem("bm-panel", open ? "1" : "0");
  }
  $("panelToggle").onclick = () => setPanel(body.classList.contains("panel-closed"));
  $("panelClose").onclick = () => setPanel(false);
  setPanel(localStorage.getItem("bm-panel") !== "0" && innerWidth > 760);

  function setPanelWidth(w) {
    w = Math.max(220, Math.min(520, w));
    root.style.setProperty("--panel-w", w + "px");
    localStorage.setItem("bm-panel-w", w);
  }
  if (localStorage.getItem("bm-panel-w")) setPanelWidth(+localStorage.getItem("bm-panel-w"));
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
  const inSetup = () => body.dataset.view === "setup";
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
  }
  function dropNote(text) { $("dropNote").textContent = text; $("dropNote").hidden = !text; }
  addEventListener("dragenter", (e) => { if (carriesFiles(e) && inSetup()) { dragDepth++; body.classList.add("dragging"); } });
  addEventListener("dragleave", (e) => { if (carriesFiles(e) && --dragDepth <= 0) endDrag(); });
  addEventListener("dragover", (e) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = inSetup() ? "copy" : "none";
    if (inSetup()) markZone(e.target.closest && e.target.closest("#toCard") ? "dst" : "src");
  });
  addEventListener("drop", (e) => { e.preventDefault(); const z = dropZone; endDrag(); dropZone = z; });

  window.bmDropped = async (items) => {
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
      dropNote(items.length > 1 ? `Took “${first.name}”. BigMove sends one file or folder at a time; put several in one folder to send them together.` : "");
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
    state.info = null; state.pre = null;
    const run = ++checkRun;
    if (!state.src || !state.dst) { updateSummary(); return; }
    updateSummary();
    const counting = (n, b, secs) => {
      const early = state.pre && !state.pre.error;
      let card = $("summary").querySelector(".sum-card.counting");
      if (!card) {
        $("summary").innerHTML = `<div class="sum-card counting"><div class="count-row">`
          + `<span class="pill wait">Counting files…</span>`
          + `<span class="num"><b data-roll="files">0</b> files</span>`
          + `<span class="num"><b data-roll="bytes">0 B</b> so far</span>`
          + `<span class="rate" id="countRate"></span></div>`
          + `<div class="scanbar" aria-hidden="true"><i></i></div>`
          + `<div class="hint" id="countHint"></div></div>`;
        card = $("summary").querySelector(".sum-card.counting");
      }
      roll(card.querySelector('[data-roll="files"]'), n, (v) => Math.round(v).toLocaleString());
      roll(card.querySelector('[data-roll="bytes"]'), b, bytes);
      $("countRate").textContent = secs > 1 && n ? Math.round(n / secs).toLocaleString() + " files/s" : "";
      $("countHint").textContent = early ? "You can start now. BigMove keeps counting while it copies." : "";
      updateSummary();
    };
    if (api.precheck) {                            // the quick checks first, so Start works at once
      const pre = await api.precheck(state.src.path, state.dst.path);
      if (run !== checkRun) return;
      state.pre = pre;
      if (pre.error) { state.info = pre; updateSummary(); return; }
    }
    counting(0, 0, 0);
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
      if (s) counting(s.files, s.bytes, s.seconds);
      await new Promise((r) => setTimeout(r, 200));
    }
  }

  // Numbers glide to their new value instead of jumping (the counting box)
  function roll(el, target, fmt) {
    if (!el) return;
    el._to = target;
    if (reduceMotion) { el.textContent = fmt(target); el._v = target; return; }
    if (el._busy) return;
    el._busy = true;
    el._v = el._v || 0;
    const step = () => {
      const d = el._to - el._v;
      el._v = Math.abs(d) < 1 ? el._to : el._v + d * 0.22;
      el.textContent = fmt(el._v);
      if (el._v !== el._to && el.isConnected) requestAnimationFrame(step); else el._busy = false;
    };
    requestAnimationFrame(step);
  }

  function updateSummary() {
    const info = state.info, s = $("summary"), btn = $("startBtn");
    if (!info && state.src && state.dst && s.querySelector(".counting")) {
      // still counting: leave the live count alone. Start already works when the
      // quick checks passed; the copy then counts as it goes.
      const early = !!(state.pre && !state.pre.error);
      btn.textContent = "Start " + (mode() === "move" ? "moving" : "copying") + (early ? " now" : "");
      btn.disabled = !early;
      $("clashSet").hidden = !(early && state.pre.exists);
      document.querySelector(".route").classList.toggle("ready", early);
      return;
    }
    const verb = mode() === "move" ? "moving" : "copying";
    btn.textContent = "Start " + verb;
    btn.disabled = true;
    document.querySelector(".route").classList.toggle("ready", !!(info && !info.error));
    const add = $("toCard").querySelector(".cap-add");
    add.style.width = "0";
    $("clashSet").hidden = !(info && info.exists);
    if (!info) { s.innerHTML = ""; return; }
    if (info.error) { s.innerHTML = `<div class="sum-card"><span class="pill bad">${esc(info.error)}</span></div>`; return; }

    const instant = mode() === "move" && info.same_drive && !info.exists;
    const needs = info.same_drive ? 0 : info.bytes;
    const fits = needs <= info.free;
    let status;
    if (instant) status = `<span class="pill">Same drive, so the move is instant</span>`;
    else if (!fits) status = `<span class="pill bad">Not enough space: needs ${bytes(needs)}, ${bytes(info.free)} free</span>`;
    else status = `<span class="pill">Fits · ${bytes(info.free - needs)} free afterwards</span>`;
    s.innerHTML = `<div class="sum-card"><span><b>${plural(info.files, "file")}</b></span><span><b>${bytes(info.bytes)}</b></span>${status}</div>`;

    // Show on the destination bar how much space the transfer will take
    const d = state.dst.drive;
    if (d && needs) { add.style.width = Math.min(100 - d.used / d.total * 100, needs / d.total * 100) + "%"; add.classList.toggle("over", !fits); }
    btn.disabled = !fits;
  }
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---------- run ----------
  $("startBtn").onclick = async () => {
    const ok = await api.start(state.src.path, state.dst.path, mode(), clash());
    if (!ok) return;
    Object.assign(state, { speeds: [], peak: 0, lastRecentKey: "", lastLogged: 0, targetPct: 0, lastDone: 0 });
    $("log").innerHTML = "";
    $("fcRoute").textContent = `${state.src.drive?.name || "Source"} → ${state.dst.drive?.name || "Destination"} · ${state.dst.name}`;
    $("fcRoute").title = state.src.path + "  →  " + state.dst.path;
    $("fcMode").textContent = ""; $("fcRate").textContent = "rate –";
    if (!fig && window.FlowFig) fig = window.FlowFig($("fig"));
    fig && fig.set({ active: true, mbps: 0, pct: 0, lanes: 1, held: 0 });
    state.landed = 0;
    $("landL").textContent = "Files landing on " + (state.dst.name || "the destination");
    $("landR").textContent = "";
    body.dataset.view = "run";                    // show the strip first, so it can measure itself
    if (!land && window.Landing) land = window.Landing($("land"), $("landTip"));
    if (land) { land.refresh(); land.set({ pct: 0, totalBytes: 0, active: true }); }
    paintPct(0);
    body.dataset.view = "run";
    body.classList.add("active");
    clearInterval(state.timer);
    state.timer = setInterval(poll, 250);
    requestAnimationFrame(frame);
    poll();
  };
  $("cancelBtn").onclick = () => { $("cancelBtn").textContent = "Stopping…"; api.cancel(); };

  let last = null;
  async function poll() {
    const s = await api.status();
    if (!s) return;
    last = s;
    render(s);
    if (["done", "cancelled", "failed"].includes(s.state)) {
      clearInterval(state.timer);
      body.classList.remove("active");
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
    const asks = s.questions || [];
    // While still counting, the totals only grow: say "at least"
    const atLeast = s.counting ? "at least " : "";
    $("gaugeSub").textContent = s.state === "checking" ? (s.total_files ? "Counting · " + plural(s.total_files, "file") : "Getting ready")
      : s.state === "cleaning" ? "Removing originals"
      : s.state === "waiting" ? "Waiting for your answer"
      : `${bytes(s.done_bytes)} of ${atLeast}${bytes(s.total_bytes)}`;

    $("tSent").textContent = bytes(s.done_bytes);
    $("tSentSub").textContent = "of " + atLeast + bytes(s.total_bytes);
    $("tFiles").textContent = s.done_files.toLocaleString();
    $("tFilesSub").textContent = "of " + atLeast + s.total_files.toLocaleString() + (s.counting ? " · counting" : "") + (s.skipped ? ` · ${s.skipped} skipped` : "") + (s.error_count ? ` · ${s.error_count} failed` : "") + (asks.length ? ` · ${asks.length} on hold` : "");
    $("tSpeed").textContent = s.speed > 0 ? bytes(s.speed) : "–";
    $("tSpeedSub").textContent = s.speed_note ? s.speed_note.replace(/ \(.*\)$/, "") : "per second";

    // the figure and its corner read-outs
    const turbo = /^Turbo/.test(s.speed_note || "");
    $("fcMode").textContent = turbo ? "turbo ×" + s.workers : s.workers === 1 && s.speed_note ? "one at a time" : s.speed_note ? s.workers + " at a time" : "";
    $("fcMode").classList.toggle("turbo", turbo);
    $("fcRate").textContent = s.speed > 0 ? "rate " + bytes(s.speed) + "/s" : "rate –";
    $("fcState").textContent = asks.length ? plural(asks.length, "file") + " on hold"
      : { checking: "counting", running: s.counting ? (s.mode === "move" ? "moving" : "copying") + " · counting" : (s.mode === "move" ? "moving" : "copying"),
          waiting: "waiting for you", cleaning: "removing originals", done: "done", failed: "stopped", cancelled: "stopped" }[s.state] || s.state;
    if (land) {
      const fresh = s.done_files - (state.landed || 0);
      state.landed = s.done_files;
      if (fresh > 0) land.land(fresh);
      land.set({ pct, totalBytes: s.total_bytes, active: ["running", "checking"].includes(s.state) });
      $("landR").textContent = plural(s.done_files, "file") + " in" + (s.counting ? " · still counting" : "");
    }
    if (fig) fig.set({ active: ["running", "checking"].includes(s.state) && !(s.state === "running" && asks.length && s.speed <= 0),
      mbps: s.speed / 1048576, pct, lanes: turbo ? 3 : s.workers > 1 ? 2 : 1, held: asks.length });
    // The time left is always filled in: a number as soon as any data has moved,
    // otherwise words that say why there is no number yet.
    const left = timeLeft(s, asks);
    $("tLeft").textContent = left;
    const finish = s.left > 0 ? "done about " + new Date(Date.now() + s.left * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) + " · " : "";
    $("tLeftSub").textContent = finish + duration(s.elapsed) + " so far";
    if (["running", "waiting", "cleaning", "checking"].includes(s.state)) {
      document.title = `${shown}% · ${left} · BigMove`;
    }
    renderAsk(s, asks);

    $("curName").textContent = "\u200E" + (s.current || "–");
    $("curSize").textContent = s.current_size ? `${bytes(s.current_done)} of ${bytes(s.current_size)}` : "";
    $("curBar").style.width = s.current_size ? Math.min(100, s.current_done / s.current_size * 100) + "%" : "0";

    if (s.state === "running") {
      state.speeds.push(s.speed);
      if (state.speeds.length > 160) state.speeds.shift();
      state.peak = Math.max(state.peak, s.speed);
      $("chartPeak").textContent = "peak " + bytes(state.peak) + "/s";
      drawChart();
    }
    state.rate = s.speed;
    renderLog(s);
  }

  function timeLeft(s, asks) {
    if (s.state === "checking") return "Counting…";
    if (s.state === "waiting" || (s.left === 0 && asks.length)) return "Waiting for you";
    if (s.state === "cleaning") return s.left ? duration(s.left) : "Almost done";
    if (s.left == null) return "Estimating…";
    if (s.counting) return "≥ " + duration(Math.max(1, s.left));   // more files may still be found
    return s.left < 1 ? "Almost done" : duration(s.left);
  }

  // Files on hold: ask about each one; the rest of the transfer keeps going
  function renderAsk(s, asks) {
    $("askCard").hidden = !asks.length;
    if (!asks.length) { state.askKey = ""; return; }
    const drive = asks.find((q) => q.kind === "drive");
    $("askTitle").textContent = drive ? "The destination drive stopped working"
      : asks.length === 1 ? "1 file needs your answer" : `${asks.length} files need your answer`;
    $("askNote").textContent = drive ? "Copying is paused. Plug the drive back in or restart, then press Try again. Stop keeps what already arrived."
      : s.state === "waiting"
      ? "Everything else is finished. BigMove is waiting for your answer."
      : "BigMove keeps sending the other files while you decide.";
    $("retryAll").hidden = $("skipAll").hidden = asks.length < 2;
    const key = asks.map((q) => q.id + (q.answer || "")).join(",");
    if (key === state.askKey) return;
    state.askKey = key;
    $("askList").innerHTML = asks.map((q) =>
      `<li data-id="${q.id}" class="${q.answer ? "answered" : ""}">` +
      `<span class="ask-name" title="${esc(q.name)}">&lrm;${esc(q.name)}</span>` +
      `<span class="ask-btns">` + (q.answer
        ? `<span class="muted">${q.answer === "retry" ? "Trying again…" : "Skipping…"}</span>`
        : `<button class="mini-btn go" data-do="retry">Try again</button><button class="mini-btn" data-do="skip">${q.kind === "remove" ? "Leave it" : q.kind === "drive" ? "Stop" : "Skip"}</button>`) +
      `</span><span class="ask-why">${esc(q.reason)}</span></li>`).join("");
  }
  $("askList").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-do]");
    if (!b) return;
    const li = b.closest("li");
    li.classList.add("answered");
    li.querySelectorAll("button").forEach((x) => { x.disabled = true; });
    await api.answer(+li.dataset.id, b.dataset.do);
    poll();
  });
  $("retryAll").onclick = () => Promise.resolve(api.answer_all("retry")).then(poll);
  $("skipAll").onclick = () => Promise.resolve(api.answer_all("skip")).then(poll);
  $("trayBtn").onclick = () => api.hide_to_tray();

  // The figure leans a little towards the pointer
  $("stageFig").addEventListener("pointermove", (e) => {
    if (reduceMotion) return;
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", ((e.clientX - r.left) / r.width * 2 - 1).toFixed(2));
    e.currentTarget.style.setProperty("--my", ((e.clientY - r.top) / r.height * 2 - 1).toFixed(2));
  });
  $("stageFig").addEventListener("pointerleave", (e) => { e.currentTarget.style.setProperty("--mx", 0); e.currentTarget.style.setProperty("--my", 0); });

  // About
  const aboutOpen = (on) => { $("about").hidden = !on; if (on) $("aboutClose").focus(); else $("aboutBtn").focus(); };
  $("aboutBtn").onclick = () => aboutOpen(true);
  $("aboutClose").onclick = () => aboutOpen(false);
  $("about").addEventListener("click", (e) => { if (e.target === $("about")) aboutOpen(false); });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("about").hidden) aboutOpen(false); });
  document.querySelectorAll("[data-link]").forEach((b) => { b.onclick = () => api.open_link && api.open_link(b.dataset.link); });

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
      || `<li class="empty">Files will appear here as they arrive.</li>`;
  }

  // The ring glides towards the real percentage; the figure's belt runs at the real speed
  function paintPct(p) {
    state.shownPct = p;
    $("ringFill").style.strokeDashoffset = (552.92 * (1 - p / 100)).toFixed(2) + "px";
  }
  function frame(t) {
    if (body.dataset.view !== "run") { state.lastFrame = 0; return; }
    const dt = state.lastFrame ? Math.min(100, t - state.lastFrame) : 16;
    state.lastFrame = t;
    const cur = state.shownPct || 0, tgt = state.targetPct || 0;
    if (Math.abs(tgt - cur) > 0.01) paintPct(cur + (tgt - cur) * Math.min(1, dt / 180));
    if (fig) fig.tick(dt);
    if (land) land.tick(dt);
    requestAnimationFrame(frame);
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
    g.fillStyle = muted; g.font = "12px " + css.getPropertyValue("--font");
    g.fillText(bytes(max / 1.15) + "/s", 4, 14);
  }
  addEventListener("resize", drawChart);

  // ---------- done ----------
  function showDone(s) {
    const badge = $("badge"), use = $("badgeUse");
    badge.className = "badge";
    let title, text;
    if (s.state === "done") {
      use.setAttribute("href", "#i-check");
      title = s.mode === "move" ? "All moved" : "All copied";
      text = s.instant ? "Same drive, so it was moved instantly." :
        `${plural(s.done_files - s.skipped, "file")} arrived safely in ${esc(state.dst.name)}.` + (s.skipped ? ` ${s.skipped} skipped.` : "");
    } else if (s.state === "cancelled") {
      use.setAttribute("href", "#i-x"); badge.classList.add("warn");
      title = "Stopped"; text = s.message;
    } else {
      use.setAttribute("href", "#i-x"); badge.classList.add("bad");
      title = "Finished with problems"; text = s.message + " The Activity panel lists each file.";
      setPanel(true);
    }
    document.title = "BigMove";
    $("askCard").hidden = true;
    $("doneTitle").textContent = title;
    $("doneText").textContent = text;
    $("dSent").textContent = bytes(s.done_bytes);
    $("dFiles").textContent = (s.done_files - s.skipped - s.error_count).toLocaleString();
    $("dSpeed").textContent = s.elapsed > 0.2 && !s.instant ? bytes(s.done_bytes / s.elapsed) + "/s" : "Instant";
    $("dTime").textContent = s.elapsed < 1 ? "< 1 s" : duration(s.elapsed);
    body.dataset.view = "done";
    $("cancelBtn").textContent = "Cancel";
  }
  $("revealBtn").onclick = () => api.reveal(state.info?.target || state.pre?.target || state.dst.path);
  $("againBtn").onclick = () => {
    state.src = null; state.info = null; state.pre = null;
    const c = $("fromCard");
    c.className = "end empty";
    c.querySelector(".end-name").textContent = "Nothing chosen yet";
    c.querySelector(".end-path").textContent = "";
    c.querySelector(".cap").hidden = true;
    if (state.dst) api.drive(state.dst.path).then((d) => { state.dst.drive = d; fillEnd($("toCard"), state.dst, "drive"); });
    updateSummary();
    body.dataset.view = "setup";
  };

  // ---------- connect to Python (or a demo when opened in a browser) ----------
  function ready(a) {
    api = a;
    Promise.resolve(a.version()).then((v) => { const t = /^[0-9]/.test(v) ? "v" + v : v; $("ver").textContent = t; $("aboutVer").textContent = t; });
    if (a.tray_available) Promise.resolve(a.tray_available()).then((v) => { $("trayBtn").hidden = !v; });
  }
  if (window.pywebview && window.pywebview.api) ready(window.pywebview.api);
  else window.addEventListener("pywebviewready", () => ready(window.pywebview.api));
  if (location.search.includes("demo") && window.BigMoveDemo) ready(window.__demoApi = window.BigMoveDemo());
})();
