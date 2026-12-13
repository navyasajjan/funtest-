"""Read an APK's package name (e.g. "ahaflix.tv") from its binary AndroidManifest.xml, with no Android tools.

Knowing the name before installing means a reinstall never depends on spotting "which app is new", so an app left on
the device by an earlier (or failed) run is simply updated. Returns None for anything it cannot read.
"""
import struct
import zipfile
from pathlib import Path

START_ELEMENT, STRING_POOL, NO_VALUE = 0x0102, 0x0001, 0xFFFFFFFF


def _strings(data: bytes, pos: int) -> list[str]:
    _, header, _, count, _, flags, start = struct.unpack_from("<HHIIIII", data, pos)
    utf8 = bool(flags & 0x100)
    out = []
    for i in range(count):
        at = pos + start + struct.unpack_from("<I", data, pos + header + 4 * i)[0]
        if utf8:
            at += 2 if data[at] & 0x80 else 1           # length in UTF-16 units (skipped)
            n = data[at]
            if n & 0x80:
                n, at = ((n & 0x7F) << 8) | data[at + 1], at + 2
            else:
                at += 1
            out.append(data[at:at + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", data, at)[0]
            if n & 0x8000:
                n, at = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, at + 2)[0], at + 4
            else:
                at += 2
            out.append(data[at:at + 2 * n].decode("utf-16-le", "replace"))
    return out


def package_name(apk: Path) -> str | None:
    try:
        with zipfile.ZipFile(apk) as z:
            data = z.read("AndroidManifest.xml")
        strings: list[str] = []
        pos = 8  # after the file's own header
        while pos + 8 <= len(data):
            kind, _, size = struct.unpack_from("<HHI", data, pos)
            if kind == STRING_POOL and not strings:
                strings = _strings(data, pos)
            elif kind == START_ELEMENT and strings:
                name = struct.unpack_from("<I", data, pos + 20)[0]
                first, each, count = struct.unpack_from("<HHH", data, pos + 24)
                if strings[name] == "manifest":
                    for i in range(count):
                        _, attr, raw = struct.unpack_from("<III", data, pos + 16 + first + i * each)
                        if strings[attr] == "package" and raw != NO_VALUE:
                            return strings[raw] or None
                    return None
            if size <= 0:
                return None
            pos += size
    except (OSError, KeyError, zipfile.BadZipFile, struct.error, IndexError, UnicodeError):
        return None
    return None
