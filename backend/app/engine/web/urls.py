"""URL helpers. A *template* names a page type: /products/17 and /products/18 are both /products/{n}."""
import hashlib
import re
from urllib.parse import parse_qsl, urldefrag, urlsplit

_HEXID = re.compile(r"^[0-9a-f]{8,}$|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_SLUG_WITH_ID = re.compile(r"^(.+?)-(\d{2,})$")  # e.g. blue-lamp-1234
DOWNLOADS = (".pdf", ".zip", ".exe", ".apk", ".dmg", ".mp4", ".mp3", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp")


def _segment(s: str) -> str:
    if s.isdigit():
        return "{n}"
    if _HEXID.match(s):
        return "{id}"
    if m := _SLUG_WITH_ID.match(s):
        return "{slug}-{n}" if m.group(1) else s
    return s


def template(url: str) -> str:
    """Path + query with ids replaced; the origin and #fragment are left out."""
    u = urlsplit(urldefrag(url)[0])
    path = "/" + "/".join(_segment(s) for s in u.path.split("/") if s)
    if u.query:
        q = sorted({(k, "{n}" if v.isdigit() else "{v}") for k, v in parse_qsl(u.query, keep_blank_values=True)})
        path += "?" + "&".join(f"{k}={v}" for k, v in q)
    return path


def same_origin(a: str, b: str) -> bool:
    x, y = urlsplit(a), urlsplit(b)
    return (x.scheme, x.netloc) == (y.scheme, y.netloc)


def clean(url: str) -> str:
    return urldefrag(url)[0]


def is_download(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(DOWNLOADS)


def fingerprint(tmpl: str, skeleton: str) -> str:
    """A page type: same template and same structure. 12 hex chars."""
    return hashlib.sha1(f"{tmpl}|{skeleton}".encode()).hexdigest()[:12]
