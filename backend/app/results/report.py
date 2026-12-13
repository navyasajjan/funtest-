"""Reports: the functional report (one run's results, failures first) and the discovery report (what is known about an
app: screens, elements and what each proved, links, what is left). Each as HTML, PDF, JSON or CSV."""
import csv
import io
import json
from html import escape
from typing import Any

from app.results.repo import STATUSES

COLOR = {"PASS": "#2b8a3e", "FAIL": "#c92a2a", "BLOCKED": "#b35c00", "INCONCLUSIVE": "#5d6673"}


def render(project: dict[str, Any], run: dict[str, Any], rows: list[dict[str, Any]], counts: dict[str, int],
           evidence_url: str) -> str:
    def badge(s: str) -> str:
        return f'<b style="color:{COLOR[s]}">{s}</b>'

    def ev_links(r: dict[str, Any]) -> str:
        return " · ".join(f'<a href="{evidence_url}/{e["id"]}">{escape(e["type"])}{"" if e["step_n"] is None else " " + str(e["step_n"])}</a>'
                          for e in r.get("evidence", []))

    items = "".join(f"""<tr><td>{badge(r['status'])}{'<br><small>' + escape(r['severity']) + '</small>' if r['severity'] else ''}</td>
<td><b>{escape(r['title'])}</b><br><small>{escape(r['key'])}</small></td>
<td>{escape(r['actual'])}<br><small>{escape(r['reason'])}</small></td><td><small>{ev_links(r)}</small></td></tr>""" for r in rows)
    tiles = "".join(f'<div class="tile"><div style="color:{COLOR[s]}">{counts[s]}</div>{s}</div>' for s in STATUSES)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Run {run['id']} · {escape(project['name'])}</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1b1f24}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #e2e5ea;padding:.5rem;text-align:left;vertical-align:top}}
.tiles{{display:flex;gap:1rem;margin:1rem 0}}.tile{{border:1px solid #e2e5ea;border-radius:8px;padding:.5rem 1rem;text-align:center}}
.tile div{{font-size:1.6rem;font-weight:700}}small{{color:#5d6673}}</style></head><body>
<h1>Test report · {escape(project['name'])}</h1>
<p>Run #{run['id']} ({escape(run['kind'])}) · {escape(str(run['state']))} · started {run['created_at']:%Y-%m-%d %H:%M} · ended {run['ended_at'] or '–'}</p>
<div class="tiles">{tiles}</div>
<table><thead><tr><th>Result</th><th>Test case</th><th>What happened</th><th>Evidence</th></tr></thead><tbody>{items}</tbody></table>
</body></html>"""


STYLE = """body{font:14px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1b1f24}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #e2e5ea;padding:.4rem;text-align:left;vertical-align:top}
.tiles{display:flex;flex-wrap:wrap;gap:1rem;margin:1rem 0}.tile{border:1px solid #e2e5ea;border-radius:8px;padding:.5rem 1rem;text-align:center}
.tile div{font-size:1.6rem;font-weight:700}small{color:#5d6673}h2{margin-top:2rem}"""
STATUS_WORDS = {"identified": "Found, not tried yet", "interacted": "Pressed (not verified)", "navigation_verified": "Opens the right screen",
                "functionally_verified": "Works", "failed": "Failed", "blocked": "Not pressed (safety)", "not_found": "Not found"}


def render_discovery(project: dict[str, Any], app: dict[str, Any], d: dict[str, Any]) -> str:
    """d: overview, screens, elements, journeys (see discovery.repo)."""
    ov = d["overview"]
    tiles = "".join(f'<div class="tile"><div>{v}</div>{escape(k)}</div>' for k, v in (
        ("Screens", ov["screens"]), ("Elements", ov["elements"]), ("Links between screens", ov["journeys"]),
        ("Actions recorded", ov["actions"]), ("Test cases", sum(ov["cases"].values()))))
    status_tiles = "".join(f'<div class="tile"><div>{n}</div>{escape(STATUS_WORDS.get(st, st))}</div>'
                           for st, n in sorted(ov["elements_by_status"].items()))
    by_screen: dict[int, list[dict[str, Any]]] = {}
    for e in d["elements"]:
        by_screen.setdefault(e["screen_id"], []).append(e)
    sections = []
    for sc in d["screens"]:
        rows = "".join(f"<tr><td>{escape(e['name'])}</td><td>{escape(e['kind'])}</td><td>{escape(STATUS_WORDS.get(e['status'], e['status']))}</td>"
                       f"<td>{e['actions']}</td></tr>" for e in by_screen.get(sc["id"], []))
        sections.append(f"<h3>{escape(sc['title'] or sc['template'])} <small>level {sc['level'] or '–'} · {escape(sc['feature'] or '')} · "
                        f"{escape(sc['template'])}</small></h3>"
                        + (f"<table><thead><tr><th>Element</th><th>Kind</th><th>Status</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table>"
                           if rows else "<p><small>No elements stored for this screen.</small></p>"))
    names = {n["fingerprint"]: n["title"] or n["template"] for n in d["journeys"]["nodes"]}
    links = "".join(f"<tr><td>{escape(names.get(x['from_fp'], x['from_fp']))}</td><td>{escape(x['element'])}</td>"
                    f"<td>{escape(names.get(x['to_fp'], x['to_fp']))}</td></tr>" for x in d["journeys"]["edges"])
    left = [e for e in d["elements"] if e["status"] in ("identified", "interacted", "not_found")]
    left_rows = "".join(f"<tr><td>{escape(e['screen_title'] or e['template'])}</td><td>{escape(e['name'])}</td>"
                        f"<td>{escape(STATUS_WORDS.get(e['status'], e['status']))}</td></tr>" for e in left[:500])
    model = ov["model"] or {}
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Discovery · {escape(app['name'])}</title>
<style>{STYLE}</style></head><body>
<h1>Application discovery report · {escape(app['name'])}</h1>
<p>{escape(project['name'])} · map version {model.get('version', '–')} · features: {escape(", ".join(ov["features"]) or "–")}</p>
<div class="tiles">{tiles}</div><h2>Elements by status</h2><div class="tiles">{status_tiles or "<p>No elements yet.</p>"}</div>
<h2>Navigation (screen → press → screen)</h2>
<table><thead><tr><th>From</th><th>Press</th><th>Opens</th></tr></thead><tbody>{links}</tbody></table>
<h2>Screens and elements</h2>{"".join(sections) or "<p>Nothing explored yet.</p>"}
<h2>Not verified yet ({len(left)})</h2>
<table><thead><tr><th>Screen</th><th>Element</th><th>Status</th></tr></thead><tbody>{left_rows}</tbody></table>
</body></html>"""


def to_json(data: Any) -> str:
    return json.dumps(data, indent=2, default=str)


def to_csv(rows: list[dict[str, Any]], columns: list[str]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    for r in rows:
        w.writerow([json.dumps(r.get(c), default=str) if isinstance(r.get(c), (dict, list)) else r.get(c) for c in columns])
    return buf.getvalue()


def to_pdf(html: str) -> bytes:
    """The HTML report printed by Chromium (already installed for testing): no extra PDF library."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="domcontentloaded")
            return page.pdf(format="A4", print_background=True, margin={"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"})
        finally:
            browser.close()
