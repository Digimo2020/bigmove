/* BigMove: the transfer figure. An isometric line drawing, after the Hairline style
   (github.com/lucasmarkes/hairline, MIT): rounded solids drawn as a silhouette and
   one dim crease, opaque plates painted back to front, one bright accent, no words
   inside the drawing.

   Two drives stand on a plinth with a belt between them. Files ride the belt from
   the source into the destination, as fast as the real copy; in turbo there are
   three lanes. Ten dots on the destination's lid light up as it fills. Files waiting
   for an answer sit to the side, off the belt.

   FlowFig(svg) -> { set(o), tick(dtMs) }. set takes { active, mbps, pct, lanes, held }.
   tick moves the belt; it returns true while anything is still moving. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const TH = 20 * Math.PI / 180, CO = Math.cos(TH), SI = Math.sin(TH);
  const S = 1.35, CX = 200, CY = 84;
  const P = (x, y, z) => [CX + (x * CO - y * SI) * S, CY + (x * SI + y * CO) * S * 0.5 - z * S * 0.9];
  const depth = (x, y) => x * SI + y * CO;          // larger is nearer the viewer

  // Drives, belt and crates, in world units
  const DRV = { hx: 28, hy: 30, h: 30, r: 7, at: 88 };
const PLINTH = { hx: 128, hy: 42 };
  const BELT = { x0: -DRV.at, x1: DRV.at, z0: 4, z1: 7 };
  const CRATE = { s: 11, h: 9, r: 2.6 };
  const IN = DRV.at - DRV.hx;                       // where the belt meets each drive
  const GAP = 30;                                   // spacing between crates on a lane

  function rrect(x0, y0, x1, y1, r, steps) {
    steps = steps || 4;
    const pts = [], cs = [[x1 - r, y1 - r, 0], [x0 + r, y1 - r, 90], [x0 + r, y0 + r, 180], [x1 - r, y0 + r, 270]];
    for (const [cx, cy, a0] of cs)
      for (let i = 0; i <= steps; i++) {
        const a = (a0 + 90 * i / steps) * Math.PI / 180;
        pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
      }
    return pts;
  }
  function hull(pts) {
    pts = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const lo = [], up = [];
    for (const p of pts) { while (lo.length > 1 && cr(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop(); lo.push(p); }
    for (let i = pts.length - 1; i >= 0; i--) { const p = pts[i]; while (up.length > 1 && cr(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop(); up.push(p); }
    lo.pop(); up.pop();
    return lo.concat(up);
  }
  const path = (pts, close) => "M" + pts.map((p) => p[0].toFixed(1) + " " + p[1].toFixed(1)).join("L") + (close ? "Z" : "");

  // A rounded solid: its silhouette (hull of foot and top) and one crease, the front
  // run of the top edge set in by b. Vertical corners are never drawn.
  function solid(cx, cy, hx, hy, z0, z1, r, b) {
    const foot = rrect(cx - hx, cy - hy, cx + hx, cy + hy, r);
    const sil = hull(foot.map(([x, y]) => P(x, y, z0)).concat(foot.map(([x, y]) => P(x, y, z1))));
    const inner = rrect(cx - hx + b, cy - hy + b, cx + hx - b, cy + hy - b, Math.max(0.6, r - b));
    const front = inner.map(([x, y]) => depth(x - cx, y - cy) > 0);
    let start = front.findIndex((f, i) => f && !front[(i + inner.length - 1) % inner.length]);
    const run = [];
    if (start < 0) start = 0;
    for (let k = 0; k < inner.length; k++) {
      const i = (start + k) % inner.length;
      if (!front[i]) break;
      run.push(P(inner[i][0], inner[i][1], z1));
    }
    return `<path class="sil" d="${path(sil, true)}"/><path class="crease" d="${path(run, false)}"/>`;
  }

  function FlowFig(svg) {
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    const st = { active: false, mbps: 0, pct: 0, lanes: 1, held: 0 };
    const v = { x: 0, vel: 0 };                     // belt speed, on a spring
    let phase = 0, crates = [], built = "", lastDraw = "";

    svg.innerHTML = "";
    const layer = (cls) => { const g = document.createElementNS(NS, "g"); g.setAttribute("class", cls); svg.appendChild(g); return g; };
    const gBase = layer("base"), gRoll = layer("rollers"), gBack = layer("crates"), gSrc = layer("drive src"),
      gMid = layer("crates"), gDst = layer("drive dst"), gHeld = layer("held");

    const laneYs = () => st.lanes >= 3 ? [-14, 0, 14] : st.lanes === 2 ? [-8, 8] : [0];
    const beltHy = () => st.lanes >= 3 ? 22 : st.lanes === 2 ? 16 : 10;

    function rest() {                               // the still frame: composed, not empty
      const ys = laneYs();
      crates = [];
      [-36, -4, 28].forEach((x, i) => crates.push({ x: x + (i % 2) * 4, y: ys[i % ys.length] }));
      if (ys.length > 1) crates.push({ x: 4, y: ys[ys.length - 1] }, { x: -22, y: ys[0] });
    }

    function buildStatic() {
      const key = st.lanes;
      if (built === key) return;
      built = key;
      const hy = beltHy();
      gBase.innerHTML = solid(0, 0, PLINTH.hx, PLINTH.hy, 0, 4, 12, 3)
        + solid(0, 0, DRV.at, hy, BELT.z0, BELT.z1, 3, 1.4);
      gSrc.innerHTML = solid(-DRV.at, 0, DRV.hx, DRV.hy, 4, 4 + DRV.h, DRV.r, 2.4)
        + `<path class="slot" d="${path([P(-IN + 0.2, -hy + 2, 7.5), P(-IN + 0.2, hy - 2, 7.5)], false)}"/>`;
      gDst.innerHTML = solid(DRV.at, 0, DRV.hx, DRV.hy, 4, 4 + DRV.h, DRV.r, 2.4) + '<g class="dots"></g>';
      rest();
      lastDraw = "";
      fit();
    }

    // Crop the frame to the drawing (plinth and drives), so it fills the card
    function fit() {
      const pts = [];
      for (const [x, y] of rrect(-PLINTH.hx, -PLINTH.hy, PLINTH.hx, PLINTH.hy, 12)) pts.push(P(x, y, 0), P(x, y, 4));
      for (const s of [-1, 1]) for (const [x, y] of rrect(s * DRV.at - DRV.hx, -DRV.hy, s * DRV.at + DRV.hx, DRV.hy, DRV.r))
        pts.push(P(x, y, 4 + DRV.h));
      const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]), pad = 4;
      const x0 = Math.min(...xs) - pad, y0 = Math.min(...ys) - pad;
      svg.setAttribute("viewBox", `${x0.toFixed(1)} ${y0.toFixed(1)} ${(Math.max(...xs) - x0 + pad).toFixed(1)} ${(Math.max(...ys) - y0 + pad).toFixed(1)}`);
    }

    function drawDots() {
      const g = gDst.querySelector(".dots"), lit = Math.round(st.pct / 10);
      let h = "";
      for (let i = 0; i < 10; i++) {
        const col = i % 5, row = Math.floor(i / 5);
        const [x, y] = P(DRV.at - 13 + col * 6.5, -6 + row * 12, 4 + DRV.h);
        h += `<ellipse class="dot${i < lit ? " on" : ""}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="2.2" ry="1.25"/>`;
      }
      g.innerHTML = h;
    }

    function draw() {
      const hy = beltHy();
      // rollers: short dim lines across the belt, moving with it
      let r = "";
      for (let x = -IN + ((phase % 10) + 10) % 10; x < IN; x += 10)
        r += `<path d="${path([P(x, -hy + 1.5, BELT.z1), P(x, hy - 1.5, BELT.z1)], false)}"/>`;
      // crates, back to front; the ones still inside the source are painted behind it
      const sorted = crates.slice().sort((a, b) => depth(a.x, a.y) - depth(b.x, b.y));
      let back = "", mid = "";
      for (const c of sorted) {
        const s = CRATE.s / 2, grow = Math.min(1, Math.max(0, (c.x + IN + 2) / 10));   // pushed out of the slot
        if (grow <= 0) continue;
        const h = solid(c.x, c.y, s, s, BELT.z1, BELT.z1 + CRATE.h * grow, CRATE.r, 1.3);
        if (c.x < -IN) back += h; else mid += h;
      }
      // files on hold: set down on the plinth, in front of the source
      let held = "";
      for (let i = 0; i < Math.min(3, st.held); i++)
        held += solid(-DRV.at - 14 + i * 1.5, 35, CRATE.s / 2, CRATE.s / 2, 4 + i * CRATE.h, 4 + (i + 1) * CRATE.h, CRATE.r, 1.3);
      const key = r + back + mid + held;
      if (key === lastDraw) return;
      lastDraw = key;
      gRoll.innerHTML = r; gBack.innerHTML = back; gMid.innerHTML = mid; gHeld.innerHTML = held;
    }

    function set(o) {
      const lanes = o.lanes !== undefined && o.lanes !== st.lanes;
      Object.assign(st, o);
      if (lanes) built = "";
      buildStatic();
      drawDots();
      draw();
    }

    function tick(dtMs) {
      const dt = Math.min(0.1, dtMs / 1000);
      const target = st.active && st.mbps > 0 && !reduce.matches ? Math.min(95, 16 + 13 * Math.log2(1 + st.mbps)) : 0;
      // spring k100 c18 m1: the speed follows the copy without jumps
      const a = 100 * (target - v.x) - 18 * v.vel;
      v.vel += a * dt; v.x += v.vel * dt;
      if (Math.abs(target - v.x) < 0.05 && Math.abs(v.vel) < 0.05) { v.x = target; v.vel = 0; }
      if (v.x <= 0.01) { draw(); return target > 0; }
      const dx = v.x * dt;
      phase += dx;
      for (const c of crates) c.x += dx;
      crates = crates.filter((c) => c.x < DRV.at);            // gone into the destination
      laneYs().forEach((y, i, ys) => {                         // keep each lane fed, lanes staggered
        const lane = crates.filter((c) => c.y === y);
        const first = lane.reduce((m, c) => Math.min(m, c.x), Infinity);
        const gap = GAP * (ys.length > 1 ? 1.35 : 1);
        if (first === Infinity ? phase > i * gap / ys.length : first > -IN - 10 + gap) crates.push({ x: -IN - 10, y });
      });
      draw();
      return true;
    }

    buildStatic();
    drawDots();
    draw();
    return { set, tick };
  }

  window.FlowFig = FlowFig;
})();
