// Runs inside the page. Returns what Discover needs: visible links, buttons, tabs, search boxes, forms, videos,
// and a structural "skeleton" used to group pages of the same type. Pierces open shadow roots.
() => {
  const all = (sel, root = document) => {
    const out = [...root.querySelectorAll(sel)];
    for (const el of root.querySelectorAll("*")) if (el.shadowRoot) out.push(...all(sel, el.shadowRoot));
    return out;
  };
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && !el.closest("[hidden]");
  };
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim().slice(0, 80);
  const labelOf = (el) => {
    if (el.getAttribute("aria-label")) return clean(el.getAttribute("aria-label"));
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) return clean(l.innerText); }
    return clean(el.innerText || el.value || el.title || el.placeholder || el.getAttribute("name"));
  };
  const cssPath = (el) => {
    if (el.id) return `#${CSS.escape(el.id)}`;
    const parts = [];
    for (let n = el; n && n.nodeType === 1 && n !== document.body; n = n.parentElement) {
      if (n.id) { parts.unshift(`#${CSS.escape(n.id)}`); break; }
      let i = 1;
      for (let s = n.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === n.tagName) i++;
      parts.unshift(`${n.tagName.toLowerCase()}:nth-of-type(${i})`);
    }
    return parts.join(" > ");
  };
  const testid = (el) => el.getAttribute("data-testid") || el.getAttribute("data-test") || null;
  const loc = (el, role, name) => ({ testid: testid(el), role, name, css: cssPath(el) });
  // where it sits on the page (page coordinates), for highlighting; kept out of the locator so test steps stay stable
  const box = (el) => { const r = el.getBoundingClientRect();
    return [Math.round(r.left + scrollX), Math.round(r.top + scrollY), Math.round(r.width), Math.round(r.height)]; };

  const links = all("a[href]").filter(visible).map((a) => {
    const name = labelOf(a);
    return { name, href: a.href, inNav: !!a.closest("nav,header,[role=navigation]"), locator: loc(a, "link", name), box: box(a) };
  }).filter((l) => l.href.startsWith("http"));

  const tabs = all('[role="tab"]').filter(visible).map((t) => {
    const name = labelOf(t);
    return { name, selected: t.getAttribute("aria-selected") === "true", locator: loc(t, "tab", name), box: box(t) };
  });

  const searchInputs = all('input[type="search"], [role="search"] input, input[name="q"], input[name="query"], input[name="search"]')
    .filter(visible);
  const searchSet = new Set(searchInputs);
  const search = searchInputs.map((i) => ({ name: labelOf(i), locator: loc(i, "searchbox", labelOf(i)), box: box(i) }));

  const buttons = all('button, [role="button"], input[type="button"], input[type="submit"]')
    .filter((b) => visible(b) && b.getAttribute("role") !== "tab" && !b.disabled)
    .filter((b) => !(b.closest("form") && [...b.closest("form").elements].some((e) => searchSet.has(e))))  // the search template covers it
    .map((b) => {
      const name = labelOf(b);
      return { name, inForm: !!b.closest("form"), inNav: !!b.closest("nav,header,[role=navigation]"), submit: b.type === "submit", locator: loc(b, "button", name), box: box(b) };
    });

  const forms = all("form").filter(visible).filter((f) => ![...f.elements].some((e) => searchSet.has(e))).map((f) => ({
    action: f.action, method: (f.method || "get").toLowerCase(),
    fields: [...f.elements].filter((e) => ["INPUT", "SELECT", "TEXTAREA"].includes(e.tagName) && e.type !== "hidden").length,
    password: !!f.querySelector('input[type="password"]'),
  }));

  const videos = all("video").length;
  const headings = all("h1, h2").filter(visible).map((h) => clean(h.innerText)).slice(0, 10);
  const bucket = (n) => (n === 0 ? "0" : n < 4 ? "few" : n < 20 ? "some" : "many");
  const landmarks = ["header", "nav", "main", "aside", "footer"].filter((t) => document.querySelector(t));
  const skeleton = [
    landmarks.join(","),
    "h1:" + bucket(all("h1").length),
    "list:" + bucket(all("ul,ol").length),
    "tab:" + bucket(tabs.length),
    "form:" + bucket(forms.length),
    "search:" + bucket(search.length),
    "video:" + bucket(videos),
  ].join("|");

  return {
    title: document.title,
    h1: headings[0] || "",
    headings, links, tabs, buttons, search, forms, videos, skeleton,
    textLength: (document.body.innerText || "").trim().length,
  };
}
