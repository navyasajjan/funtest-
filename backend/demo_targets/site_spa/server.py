"""Demo single-page app whose navigation a link crawler can't see (oracle for the web explorer, EXPLORER_PLAN v3 phase 3).

- No <a href> at all: every view is opened by JavaScript (history.pushState), so only pressing finds them.
- Main navigation sits behind a hamburger menu (hidden until opened).
- Search is an icon-only button (an svg with a <title>).
- "Offers" is a clickable <div> (pointer cursor, click handler, no role).
- "Do nothing" is a button that does nothing (must end Failed, not passed).
"""
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Spa demo</title>
<style>body{font:16px system-ui;margin:0} header{display:flex;gap:1rem;align-items:center;padding:1rem;background:#eee}
#menu{display:none;flex-direction:column;padding:1rem;background:#ddd} #menu.open{display:flex}
.offer{cursor:pointer;padding:1rem;margin:1rem;border:1px solid #999;width:200px}</style></head>
<body><header>
  <button class="menu-toggle" aria-expanded="false" onclick="toggleMenu()">&#9776;</button>
  <strong>Spa demo</strong>
  <button class="search-icon" onclick="go('/search')"><svg width="16" height="16"><title>Search</title><circle cx="7" cy="7" r="5"/></svg></button>
</header>
<nav id="menu">
  <button onclick="go('/movies')">Movies</button>
  <button onclick="go('/settings')">Settings</button>
</nav>
<main id="view"></main>
<script>
const views = {
  "/": "<h1>Home</h1><div class='offer' onclick=\\"go('/offers')\\">Offers</div><button onclick=''>Do nothing</button>",
  "/movies": "<h1>Movies</h1><button onclick=\\"go('/movies/1')\\">Movie one</button>",
  "/movies/1": "<h1>Movie one</h1><p>A film.</p>",
  "/settings": "<h1>Settings</h1><button onclick=\\"this.textContent = this.textContent === 'Dark mode: off' ? 'Dark mode: on' : 'Dark mode: off'\\">Dark mode: off</button>",
  "/search": "<h1>Search</h1><input type='search' placeholder='Search movies'>",
  "/offers": "<h1>Offers</h1><p>Nothing to buy.</p>",
};
function render() { document.getElementById("view").innerHTML = views[location.pathname] || "<h1>Not found</h1>";
  document.getElementById("menu").classList.remove("open"); }
function go(p) { history.pushState({}, "", p); render(); }
function toggleMenu() { document.getElementById("menu").classList.toggle("open"); }
window.onpopstate = render; render();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = PAGE.encode() if not self.path.startswith("/favicon") else b""
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def serve(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8768
    print(f"spa demo on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
