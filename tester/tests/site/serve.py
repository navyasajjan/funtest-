"""Fixture site: `python tests/site/serve.py [port]`. Static files, plus /error500 which returns HTTP 500."""
import functools
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/error500"):
            return self.send_error(500, "Server exploded (fixture)")
        super().do_GET()

    def log_message(self, *a):
        pass


def server(port: int = 0) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(Path(__file__).parent)))


if __name__ == "__main__":
    s = server(int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
    print(f"fixture site on http://127.0.0.1:{s.server_address[1]}/")
    s.serve_forever()
