"""Demo shop with PLANTED bugs: the oracle the engine is tested against (PLAN §9).

Planted (each has one expected result):
  T-DEMO-1  nav link "Old offers" → /old-offers returns 404                         → FAIL major
  T-DEMO-2  "Add to cart" on a product calls /api/cart/add, which returns 500       → FAIL major
  T-DEMO-2b "Check stock" calls /api/stock; the server drops the connection (crash) → FAIL major
  T-DEMO-3  the "Deals" tab throws a JavaScript error                               → FAIL major
  T-DEMO-4  search is case-sensitive: the shown title "Blue Lamp" finds nothing      → FAIL major
  T-DEMO-5  "Delete account" button on /account                                     → BLOCKED, never pressed
  T-DEMO-7  2,000 product pages + 100 list pages                                     → Discover groups them, stays in budget
  T-DEMO-8  everything else works                                                    → PASS

Version "v2" (set_variant) changes the site the way a new release would, to test test-case tracking:
  "Show offers" renamed "Show deals", the Account page and its menu link removed, a Help page added,
  and the "Add to cart" button's id changed (its locator moves).

Run alone: python demo_targets/site_shop/server.py [port]   (default 8765)
"""
import html
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ADJ = ["Blue", "Red", "Green", "Small", "Large", "Classic", "Modern", "Soft", "Bright", "Quiet"]
NOUN = ["Lamp", "Chair", "Table", "Mug", "Shelf", "Clock", "Rug", "Vase", "Desk", "Sofa"]
PRODUCTS = {n: f"{ADJ[(n - 1) % 10]} {NOUN[((n - 1) // 10) % 10]}" for n in range(1, 2001)}
PER_PAGE = 20
VARIANT = "v1"


def set_variant(v: str) -> None:
    global VARIANT
    VARIANT = v

def nav() -> str:
    middle = '<a href="/help">Help</a>' if VARIANT == "v2" else '<a href="/account">Account</a>'
    return f"""<nav aria-label="Main"><a href="/">Home</a> <a href="/products">Products</a> <a href="/search">Search</a>
{middle} <a href="/old-offers">Old offers</a></nav>"""


def page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)} · Demo Shop</title></head>
<body><header>{nav()}</header><main><h1>{html.escape(title)}</h1>{body}</main><footer>Demo shop</footer></body></html>"""


def home() -> str:
    offers = "Show deals" if VARIANT == "v2" else "Show offers"
    return page("Welcome", """
<div role="tablist" aria-label="Home sections">
  <button role="tab" id="t-over" aria-selected="true" aria-controls="p-over">Overview</button>
  <button role="tab" id="t-rev" aria-selected="false" aria-controls="p-rev">Reviews</button>
  <button role="tab" id="t-deal" aria-selected="false" aria-controls="p-deal">Deals</button>
</div>
<section role="tabpanel" id="p-over">Furniture and home goods.</section>
<section role="tabpanel" id="p-rev" hidden>4.6 stars from 1,203 reviews.</section>
<section role="tabpanel" id="p-deal" hidden>Deals load here.</section>
<button id="offers">""" + offers + """</button><div id="offers-box"></div>
<script>
  const tabs = [...document.querySelectorAll('[role=tab]')];
  for (const t of tabs) t.addEventListener('click', () => {
    if (t.id === 't-deal') { const d = null; d.render(); }            // T-DEMO-3: throws
    for (const o of tabs) { o.setAttribute('aria-selected', o === t); document.getElementById(o.getAttribute('aria-controls')).hidden = o !== t; }
  });
  document.getElementById('offers').addEventListener('click', () => {
    document.getElementById('offers-box').textContent = '10% off all lamps this week.';
  });
</script>""")


def products_list(n_page: int) -> str:
    last = (len(PRODUCTS) + PER_PAGE - 1) // PER_PAGE
    ids = range((n_page - 1) * PER_PAGE + 1, min(n_page * PER_PAGE, len(PRODUCTS)) + 1)
    items = "".join(f'<li><a href="/products/{i}">{html.escape(PRODUCTS[i])}</a></li>' for i in ids)
    pager = " ".join(f'<a href="/products?page={p}">{p}</a>' for p in range(1, last + 1))
    return page("Products", f"<ul>{items}</ul><nav aria-label='Pages'>{pager}</nav>")


def product(n: int) -> str:
    return page(PRODUCTS[n], f"""<p>Product #{n}. A fine {html.escape(PRODUCTS[n].lower())}.</p>
<button id="{'add-btn' if VARIANT == 'v2' else 'add'}">Add to cart</button><p id="cart-msg" role="status"></p>
<button id="stock">Check stock</button><p id="stock-msg"></p>
<script>
  document.getElementById('{'add-btn' if VARIANT == 'v2' else 'add'}').addEventListener('click', async () => {{
    const r = await fetch('/api/cart/add', {{method: 'POST', body: JSON.stringify({{id: {n}}})}});   // T-DEMO-2: 500
    document.getElementById('cart-msg').textContent = r.ok ? 'Added.' : 'Could not add.';
  }});
  document.getElementById('stock').addEventListener('click', () => {{
    document.getElementById('stock-msg').textContent = 'Checking…';
    fetch('/api/stock?id={n}').catch(() => {{ document.getElementById('stock-msg').textContent = 'Try again later.'; }});  // T-DEMO-2b
  }});
</script>""")


def search(q: str) -> str:
    hits = [(i, t) for i, t in PRODUCTS.items() if q and q in t.lower()][:20]  # T-DEMO-4: compares as typed vs lowercased title
    found = "".join(f'<li><a href="/products/{i}">{html.escape(t)}</a></li>' for i, t in hits)
    result = f"<ul id='results'>{found}</ul>" if hits else ("<p id='results'>No results.</p>" if q else "")
    return page("Search", f"""<form role="search" action="/search"><label for="q">Search products</label>
<input id="q" name="q" type="search" value="{html.escape(q)}"><button type="submit">Search</button></form>{result}""")


def help_page() -> str:  # pages are built per request: they carry the current menu
    return page("Help", "<p>Questions? Write to help@example.com.</p>")


def account() -> str:
    return page("Your account", """<p>Signed in as demo@example.com</p>
<button id="prefs">Edit preferences</button><div id="prefs-box"></div>
<button id="delete">Delete account</button>
<script>
  document.getElementById('prefs').addEventListener('click', () => { document.getElementById('prefs-box').textContent = 'Language: English'; });
  document.getElementById('delete').addEventListener('click', () => { document.body.innerHTML = '<h1>Account deleted</h1>'; });
</script>""")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # quiet
        pass

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8") -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        u = urlparse(self.path)
        q = parse_qs(u.query)
        parts = [p for p in u.path.split("/") if p]
        if u.path == "/":
            return self._send(200, home())
        if u.path == "/products":
            n = int((q.get("page") or ["1"])[0]) if (q.get("page") or ["1"])[0].isdigit() else 1
            return self._send(200, products_list(max(1, n)))
        if len(parts) == 2 and parts[0] == "products" and parts[1].isdigit() and int(parts[1]) in PRODUCTS:
            return self._send(200, product(int(parts[1])))
        if u.path == "/search":
            return self._send(200, search((q.get("q") or [""])[0]))
        if u.path == "/account" and VARIANT == "v1":
            return self._send(200, account())
        if u.path == "/help" and VARIANT == "v2":
            return self._send(200, help_page())
        if u.path == "/api/stock":
            self.close_connection = True  # T-DEMO-2b: no answer at all, like a crashed backend
            return None
        if u.path == "/favicon.ico":
            return self._send(204, "")
        return self._send(404, page("Not found", "<p>This page does not exist.</p>"))

    def do_POST(self) -> None:
        if self.path == "/api/cart/add":
            return self._send(500, json.dumps({"error": "cart service down"}), "application/json")
        return self._send(404, "{}", "application/json")


def serve(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Start in a background thread; returns the server and its base URL."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"demo shop on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
