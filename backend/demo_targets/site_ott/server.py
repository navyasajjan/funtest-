"""Demo video site with PLANTED playback bugs: the oracle for Phase 4 (T-DEMO-9..14).

  /watch/good     plays, sound, subtitles, seek and pause work        → PASS
  /watch/black    picture is black (sound is fine)                    → FAIL critical: black screen
  /watch/silent   picture fine, sound track is silent                 → FAIL critical: no sound
  /watch/frozen   picture stops changing after 3 s, clock keeps going → FAIL critical: frozen picture
  /watch/nosubs   subtitle track exists but never shows a line        → FAIL major: subtitles
  /watch/slow     download stalls mid-way                             → FAIL major: buffering

Videos are made by ffmpeg (VP8 + Opus WebM: Chromium has no H.264) on first start, into ./media (git-ignored).
Run alone: python demo_targets/site_ott/server.py [port]   (default 8767)
"""
import html
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

MEDIA = Path(__file__).resolve().parent / "media"
SECONDS = 20
SRC = f"testsrc2=size=320x180:rate=15:duration={SECONDS}"
TONE = f"sine=frequency=440:duration={SECONDS}"
VIDEOS = {
    "good":   ["-f", "lavfi", "-i", SRC, "-f", "lavfi", "-i", TONE],
    "black":  ["-f", "lavfi", "-i", f"color=black:size=320x180:rate=15:duration={SECONDS}", "-f", "lavfi", "-i", TONE],
    "silent": ["-f", "lavfi", "-i", SRC, "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={SECONDS}"],
    "frozen": ["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=3", "-f", "lavfi", "-i", TONE,
               "-vf", f"tpad=stop_mode=clone:stop_duration={SECONDS - 3}"],
}
FILES = {"good": "good", "black": "black", "silent": "silent", "frozen": "frozen", "nosubs": "good", "slow": "good"}
SUBS = {"good": "good", "nosubs": "empty", "slow": "good"}
STALL_AT, STALL_S = 0.12, 8.0  # /watch/slow: after 12% of the file (~2 s of video) the server goes quiet for 8 s


def ensure_media() -> None:
    MEDIA.mkdir(exist_ok=True)
    for name, args in VIDEOS.items():
        out = MEDIA / f"{name}.webm"
        if not out.exists():
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, "-c:v", "libvpx", "-b:v", "200k",
                            "-c:a", "libopus", "-t", str(SECONDS), str(out)], check=True)
    cues = "".join(f"\n\n{i}\n00:00:{i * 2:02d}.000 --> 00:00:{i * 2 + 2:02d}.000\nLine {i} of the story" for i in range(SECONDS // 2))
    (MEDIA / "good.vtt").write_text("WEBVTT" + cues + "\n", encoding="utf-8")
    (MEDIA / "empty.vtt").write_text("WEBVTT\n", encoding="utf-8")


def nav() -> str:
    return '<nav aria-label="Main"><a href="/">Home</a> ' + " ".join(f'<a href="/watch/{n}">{n.title()}</a>' for n in FILES) + "</nav>"


def page(title: str, body: str) -> str:
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{html.escape(title)}</title></head><body>"
            f"<header>{nav()}</header><main><h1>{html.escape(title)}</h1>{body}</main></body></html>")


def watch(name: str) -> str:
    track = (f'<track kind="subtitles" srclang="en" label="English" src="/media/{SUBS[name]}.vtt">' if name in SUBS else "")
    src = f"/media/{FILES[name]}.webm" + ("?slow=1" if name == "slow" else "")
    return page(f"Watch: {name}", f'<video id="player" width="640" height="360" controls preload="auto" src="{src}">{track}</video>')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _media(self, f: Path, slow: bool) -> None:
        data = f.read_bytes()
        ctype = "text/vtt" if f.suffix == ".vtt" else "video/webm"
        if slow:  # no ranges, one slow stream: the player must wait in the middle
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            cut = int(len(data) * STALL_AT)
            try:
                self.wfile.write(data[:cut])
                self.wfile.flush()
                time.sleep(STALL_S)
                self.wfile.write(data[cut:])
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and f.suffix == ".webm":
            start = int(m.group(1) or 0)
            end = min(int(m.group(2)) if m.group(2) else len(data) - 1, len(data) - 1)
            return self._send(206, data[start:end + 1], ctype, {"Content-Range": f"bytes {start}-{end}/{len(data)}", "Accept-Ranges": "bytes"})
        self._send(200, data, ctype, {"Accept-Ranges": "bytes"})

    def do_GET(self) -> None:
        u = urlparse(self.path)
        if u.path == "/":
            items = "".join(f'<li><a href="/watch/{n}">{n.title()}</a></li>' for n in FILES)
            return self._send(200, page("Videos", f"<ul>{items}</ul>").encode(), "text/html; charset=utf-8")
        if u.path.startswith("/watch/") and u.path[7:] in FILES:
            return self._send(200, watch(u.path[7:]).encode(), "text/html; charset=utf-8")
        if u.path.startswith("/media/"):
            f = MEDIA / Path(u.path).name
            if f.is_file():
                return self._media(f, slow="slow=1" in u.query)
        if u.path == "/favicon.ico":
            return self._send(204, b"", "text/plain")
        self._send(404, page("Not found", "").encode(), "text/html; charset=utf-8")


def serve(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    ensure_media()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8767
    ensure_media()
    print(f"demo video site on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
