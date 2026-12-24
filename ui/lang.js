/* Two languages. The app is written in English; this file shows it in Portuguese from the list in pt.js.
   It watches the window and translates each text as it appears, so app.js and Python keep one language.
   Names people typed or files they chose are marked translate="no" and left alone. lang.py does the same for menus. */
(() => {
  let lang = "en", rules = null;
  const KIND = { n: "(\\d[\\d.,\\s\\u00a0\\u202f]*)", s: "([^]+)", t: "([^]+)" };
  const makeRules = () => Object.keys(PT).filter((k) => /\{[nst]\}/.test(k)).sort((a, b) => b.replace(/\{.\}/g, "").length - a.replace(/\{.\}/g, "").length)
    .map((k) => { const kinds = []; const re = k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{([nst])\}/g, (_, c) => { kinds.push(c); return KIND[c]; }); return [new RegExp("^" + re + "$"), kinds, PT[k]]; });
  const has = (k) => Object.prototype.hasOwnProperty.call(PT, k);

  function find(text) {                                    // the Portuguese, or null when there is none
    if (has(text)) return PT[text];
    for (const [cut, glue] of [[" · ", " · "], [/(?<=[.…]) (?=[A-Z0-9])/, " "]]) {
      const parts = text.split(cut);
      if (parts.length > 1) { const done = parts.map(find); if (done.every((x) => x !== null)) return done.join(glue); }
    }
    for (const [re, kinds, pt] of rules) {
      const m = re.exec(text);
      if (m) return pt.replace(/\{(\d)\}/g, (_, i) => (kinds[i] === "t" ? find(m[+i + 1]) ?? m[+i + 1] : m[+i + 1]));
    }
    const parts = text.split(" · ");
    if (parts.length > 1) { const done = parts.map(find); if (done.some((x) => x !== null)) return done.map((x, i) => x ?? parts[i]).join(" · "); }
    return null;
  }
  function tr(text) {
    if (lang !== "pt" || !text) return text;
    const core = text.trim();
    if (!core) return text;
    const out = find(core) ?? core;
    return text.replace(core, () => out).replace(/(\d)\.(\d+ [KMGT]B)/g, "$1,$2");          // 1,25 GB
  }

  const ATTRS = ["title", "aria-label", "placeholder"];
  const seen = new WeakMap();                              // text node or element -> what it said in English, and what we wrote
  const skip = (el) => !el || el.closest('[translate="no"], textarea, [contenteditable], script, style');
  function put(key, slot, now, write) {
    const was = seen.get(key) || {};
    const en = was[slot] && was[slot].out === now ? was[slot].en : now;
    const out = tr(en);
    was[slot] = { en, out }; seen.set(key, was);
    if (out !== now) write(out);
  }
  function text(node) { if (!skip(node.parentElement)) put(node, "text", node.data, (v) => { node.data = v; }); }
  function attr(el, a) { if (el.hasAttribute(a) && !el.closest('[translate="no"]')) put(el, a, el.getAttribute(a), (v) => el.setAttribute(a, v)); }
  function walk(root) {
    if (root.nodeType === 3) return text(root);
    if (root.nodeType !== 1) return;
    const all = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = root; n; n = all.nextNode()) n.nodeType === 3 ? text(n) : ATTRS.forEach((a) => attr(n, a));
  }
  new MutationObserver((list) => {
    if (lang === "en") return;
    for (const m of list) {
      if (m.type === "childList") m.addedNodes.forEach(walk);
      else if (m.type === "characterData") text(m.target);
      else attr(m.target, m.attributeName);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });

  window.tr = tr;
  window.setLang = (to) => {
    lang = to === "pt" ? "pt" : "en";
    rules = rules || makeRules();
    document.documentElement.lang = lang === "pt" ? "pt-PT" : "en";
    walk(document.body);
  };
})();
