"""reports/<run-id>/run.json + report.html. Data arrives already masked by core."""
import json
from html import escape
from pathlib import Path

CSS = """body{font:14px/1.45 system-ui,sans-serif;margin:24px;color:#222;background:#faf9f7}
h1{font-size:20px;margin:0 0 4px}.pass{color:#17703a}.fail{color:#b3261e}
.box{background:#fff;border:1px solid #e4e0da;border-radius:8px;padding:12px 16px;margin:12px 0}
table{border-collapse:collapse;width:100%;background:#fff}td,th{border:1px solid #e4e0da;padding:6px 8px;vertical-align:top;text-align:left}
th{background:#f3f0eb}tr.bad td{background:#fdf1f0}pre{margin:0;white-space:pre-wrap;font-size:12px;max-width:520px}
img{width:180px;border:1px solid #ddd}.muted{color:#777}"""


def write(rd: Path, data: dict) -> None:
    (rd / "run.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    ok = data["passed"]
    e = lambda x: escape(str(x))  # noqa: E731
    head = (f"<h1 class={'pass' if ok else 'fail'}>{'PASS' if ok else 'FAIL'}: {e(data['name'])}</h1>"
            f"<div class=muted>{e(data['mode'])} · {e(data['platform'])} · {e(data['run_id'])} · "
            f"LLM calls: {data['llm_calls']}</div><div class=box><b>Goal:</b> {e(data['goal'])}<br>"
            f"<b>Result:</b> {e(data['reason'])}")
    if not ok and data.get("failed_step") is not None:
        head += (f"<br><b>Failed at step {e(data['failed_step'])}</b><br><b>Expected:</b> {e(data['expected'])}"
                 f"<br><b>Actually:</b> {e(data['actual'])}")
    if data.get("saved_test"):
        head += f"<br><b>Saved replay script:</b> {e(data['saved_test'])}"
    head += "</div>"
    rows = []
    for s in data["steps"]:
        shot = (f"<a href='{e(s['screenshot'])}'><img src='{e(s['screenshot'])}' loading=lazy></a>"
                if s["screenshot"] else "<span class=muted>blocked</span>")
        rows.append(
            f"<tr class={'' if s['ok'] else 'bad'}><td>{s['n']}</td><td>{e(s['kind'])}<br><b>{e(s['action'])}</b></td>"
            f"<td><details><summary>screen</summary><pre>{e(s['observation'])}</pre></details></td>"
            f"<td>{'ok' if s['ok'] else 'FAIL'}<br>{e(s['result'])}</td><td>{shot}</td>"
            f"<td>{'<br>'.join(e(x) for x in s['errors']) or '-'}</td>"
            f"<td>{'<br>'.join(e(x) for x in s['warnings']) or '-'}</td></tr>")
    html = (f"<!doctype html><meta charset=utf-8><title>{e(data['name'])}</title><style>{CSS}</style>{head}"
            "<table><tr><th>#</th><th>Action</th><th>Observation before</th><th>Result</th><th>Screenshot</th>"
            f"<th>Errors</th><th>Warnings</th></tr>{''.join(rows)}</table>")
    (rd / "report.html").write_text(html, encoding="utf-8")
