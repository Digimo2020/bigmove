/* BigMove: the landing strip. The destination drawn as a grid of cells, one cell for each
   slice of the total. Cells fill in order as data arrives; the one being filled glows.
   Every file that really finished drops in from the top (a few at a time when thousands
   arrive at once), so you can see files landing, not only a percentage.

   Landing(canvas, tipEl) -> { set(o), land(n), tick(dtMs) }
     set  { pct, totalBytes, active }  what to show now
     land n                            n more files finished since last time
     tick dtMs                         call every frame; it returns true while anything moves

   Hover a cell to see which part of the transfer it stands for. */
(function () {
  "use strict";
  const ROWS = 4, CELL = 12, GAP = 3, PITCH = CELL + GAP, TOP = 10;   // TOP: room for falling files

  function Landing(canvas, tip) {
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    const st = { pct: 0, totalBytes: 0, active: false };
    const g = canvas.getContext("2d");
    let w = 0, h = 0, dpr = 1, cols = 0, dirty = true, hover = -1;
    let parts = [], pulse = new Map(), glow = 0, queued = 0;
    const colour = {};

    function css() {
      const c = getComputedStyle(document.documentElement);
      colour.accent = c.getPropertyValue("--accent").trim() || "#0b8f7f";
      colour.empty = c.getPropertyValue("--surface-2").trim() || "#eef0f3";
      colour.line = c.getPropertyValue("--line").trim() || "#dde1e7";
    }
    function size() {
      const r = canvas.getBoundingClientRect();
      if (!r.width) return;
      dpr = devicePixelRatio || 1;
      w = Math.floor(r.width); h = TOP + ROWS * PITCH - GAP;
      canvas.style.height = h + "px";
      canvas.width = w * dpr; canvas.height = h * dpr;
      cols = Math.max(8, Math.floor((w + GAP) / PITCH));
      dirty = true;
    }
    const N = () => cols * ROWS;
    const cellXY = (i) => [Math.floor(i / ROWS) * PITCH + (w - (cols * PITCH - GAP)) / 2, TOP + (i % ROWS) * PITCH];
    const front = () => Math.min(N() - 1, Math.floor(st.pct / 100 * N()));

    function rr(x, y, s, r) {
      g.beginPath();
      g.moveTo(x + r, y); g.arcTo(x + s, y, x + s, y + s, r); g.arcTo(x + s, y + s, x, y + s, r);
      g.arcTo(x, y + s, x, y, r); g.arcTo(x, y, x + s, y, r); g.closePath();
    }

    function draw() {
      if (!w) return;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, w, h);
      const n = N(), f = front(), filled = st.pct / 100 * n;
      for (let i = 0; i < n; i++) {
        const [x, y] = cellXY(i);
        const part = Math.max(0, Math.min(1, filled - i));
        g.globalAlpha = 1;
        g.fillStyle = colour.empty;
        rr(x, y, CELL, 3); g.fill();
        if (part > 0) {
          const p = pulse.get(i) || 0;
          g.fillStyle = colour.accent;
          g.globalAlpha = part < 1 ? 0.25 + 0.75 * part : 0.72 + 0.28 * p;
          rr(x, y, CELL, 3); g.fill();
        }
        if (i === hover) { g.globalAlpha = 1; g.strokeStyle = colour.accent; g.lineWidth = 1.2; rr(x - 1, y - 1, CELL + 2, 4); g.stroke(); }
      }
      // the front cell breathes while data is arriving
      if (st.active && st.pct < 100) {
        const [x, y] = cellXY(f);
        g.globalAlpha = 0.35 + 0.25 * Math.sin(glow * 5);
        g.strokeStyle = colour.accent; g.lineWidth = 1.4;
        rr(x - 1.5, y - 1.5, CELL + 3, 4.5); g.stroke();
      }
      // files in the air
      g.fillStyle = colour.accent;
      for (const p of parts) {
        g.globalAlpha = Math.min(1, p.y / 8 + 0.2);
        rr(p.x, p.y, p.s, 2); g.fill();
      }
      g.globalAlpha = 1;
    }

    function land(n) { queued = Math.min(queued + n, 40); }

    function spawn() {
      if (!w || reduce.matches) { queued = 0; return; }
      const f = front();
      const col = Math.floor(f / ROWS);
      // files land at the front of the fill: the column being filled and the one before it
      const c = Math.max(0, col - Math.floor(Math.random() * 2));
      const row = Math.floor(Math.random() * ROWS);
      const i = Math.min(N() - 1, c * ROWS + row);
      const [x, y] = cellXY(i);
      const s = 5 + Math.random() * 5;
      parts.push({ x: x + (CELL - s) / 2, y: -s, vy: 40 + Math.random() * 60, s, to: y + (CELL - 2) / 2, cell: i });
    }

    function tick(dtMs) {
      const dt = Math.min(0.1, dtMs / 1000);
      glow += dt;
      let moving = false;
      // a few files at a time, never a flood
      if (queued > 0) {
        const k = Math.min(queued, 2);
        for (let i = 0; i < k; i++) spawn();
        queued -= k;
      }
      for (const p of parts) {
        p.vy += 900 * dt;
        p.y += p.vy * dt;
        if (p.y >= p.to) { p.dead = true; pulse.set(p.cell, 1); }
      }
      if (parts.length) { parts = parts.filter((p) => !p.dead); moving = true; }
      for (const [k, v] of pulse) {
        const nv = v - dt * 2.4;
        if (nv <= 0) pulse.delete(k); else pulse.set(k, nv);
        moving = true;
      }
      if (st.active || moving || dirty) { draw(); dirty = false; }
      return moving || st.active;
    }

    function set(o) { Object.assign(st, o); dirty = true; if (!w) size(); }

    // hover: which slice of the transfer is this cell?
    function cellAt(ev) {
      const r = canvas.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
      for (let i = 0; i < N(); i++) {
        const [cx, cy] = cellXY(i);
        if (x >= cx - 1 && x <= cx + CELL + 1 && y >= cy - 1 && y <= cy + CELL + 1) return i;
      }
      return -1;
    }
    const fmt = (b) => {
      const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
      while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
      return b.toFixed(b >= 100 || i === 0 ? 0 : b >= 10 ? 1 : 2) + " " + u[i];
    };
    canvas.addEventListener("pointermove", (ev) => {
      const i = cellAt(ev);
      if (i !== hover) { hover = i; dirty = true; }
      if (i < 0 || !st.totalBytes) { tip.hidden = true; return; }
      const a = st.totalBytes * i / N(), b = st.totalBytes * (i + 1) / N();
      const state = st.pct / 100 * N() >= i + 1 ? "arrived" : st.pct / 100 * N() > i ? "arriving now" : "waiting";
      tip.textContent = `${fmt(a)} – ${fmt(b)} · ${state}`;
      const r = canvas.getBoundingClientRect(), [cx] = cellXY(i);
      tip.style.left = Math.max(8, Math.min(r.width - 8, cx + CELL / 2)) + "px";
      tip.hidden = false;
    });
    canvas.addEventListener("pointerleave", () => { hover = -1; tip.hidden = true; dirty = true; });

    css(); size();
    if (window.ResizeObserver) new ResizeObserver(() => { size(); css(); }).observe(canvas);
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { css(); dirty = true; });
    // the theme button changes data-theme on the page: pick the new colours up
    new MutationObserver(() => { css(); dirty = true; }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return { set, land, tick, refresh: () => { css(); size(); } };
  }

  window.Landing = Landing;
})();
