"""Demo site with a login + one-time code: the oracle for Phase 3 (T-AUTH, T-DEMO-6).

  /            public home          /login       username + password (or two steps: see TWO_STEP)
  /otp         6-digit code (TOTP)  /members     needs the session     /orders  needs the session
  /logout      ends the session (the engine must never press it)

Switches for tests: state.captcha (login page shows a captcha), state.two_step (username page, then password page),
state.app_style (like many streaming apps: a language pop-up first, mobile number by default with an "Email" tab,
email then a code in 6 boxes, no password and no <form>: everything is buttons and fetch calls),
state.icon_tab (with app_style: the Email tab is only an envelope icon, which no rule can read),
state.gate (an age gate covers every page until "Yes, I am" is pressed; no rule knows these words; the home page
then has a "Wave" button that only works once the gate is gone),
expire_sessions() (every session stops working, like a server restart). state.login_posts counts password tries.
Run alone: python demo_targets/site_login/server.py [port]   (default 8766)
"""
import html
import json
import secrets as pysecrets
import sys
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.engine.totp import totp  # noqa: E402

USER, PASSWORD = "demo@example.com", "Corr3ct-Horse!battery"
TOTP_SECRET = "JBSWY3DPEHPK3PXP"


class State:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.captcha = False
        self.two_step = False
        self.login_posts = 0
        self.otp_posts = 0
        self.app_style = False
        self.icon_tab = False
        self.gate = False
        self.pending: set[str] = set()
        self.sessions: set[str] = set()


state = State()


def expire_sessions() -> None:
    state.sessions.clear()


def code_ok(code: str) -> bool:
    import time
    now = time.time()
    return any(code == totp(TOTP_SECRET, at=now + d) for d in (-30, 0, 30))


def page(title: str, body: str, signed_in: bool = False) -> str:
    nav = ('<a href="/members">Members</a> <a href="/orders">Orders</a> <a href="/logout">Log out</a>' if signed_in
           else '<a href="/">Home</a> <a href="/members">Members</a> <a href="/login">Log in</a>')
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{html.escape(title)}</title></head><body>"
            f"<header><nav aria-label='Main'>{nav}</nav></header><main><h1>{html.escape(title)}</h1>{body}</main></body></html>")


def login_form(error: str = "", step: str = "both") -> str:
    captcha = '<div class="g-recaptcha" data-sitekey="demo"><iframe title="reCAPTCHA" src="about:blank"></iframe></div>' if state.captcha else ""
    err = f'<p role="alert" class="error">{html.escape(error)}</p>' if error else ""
    user = '<label for="u">Email</label><input id="u" name="username" type="email" autocomplete="username">' if step in ("both", "user") else ""
    pw = '<label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password">' if step in ("both", "password") else ""
    hidden = '<input type="hidden" name="username" value="' + html.escape(USER) + '">' if step == "password" else ""
    return page("Log in", f'{err}<form method="post" action="/login">{user}{hidden}{pw}{captcha}<button type="submit">Continue</button></form>')


OTP_FORM = page("Enter your code", """<p>We sent a 6-digit code.</p><form method="post" action="/otp">
<label for="c">Code</label><input id="c" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6">
<button type="submit">Verify</button></form>""")


APP_LOGIN = page("Log in", """
<div id="pref" style="position:fixed;inset:0;background:#fff;z-index:9"><h2>Choose your languages</h2>
  <div class="opt"><button type="button" role="checkbox" aria-checked="false"></button><p>Telugu</p></div>
  <div class="opt"><button type="button" role="checkbox" aria-checked="false"></button><p>Tamil</p></div>
  <button id="save" disabled>Save Preference</button></div>
<div id="mobile"><input type="tel" placeholder="Enter mobile number" maxlength="10"><button class="go">Continue</button>
  <button id="toEmail">Email</button></div>
<div id="email" hidden><input type="email" placeholder="Enter email id"><button id="sendCode">Continue</button></div>
<div id="code" hidden><p>Enter the code we emailed you</p>""" + '<input type="tel" maxlength="1">' * 6 + """
  <button id="verify">Verify</button><p id="err" role="alert"></p></div>
<script>
const $ = (s) => document.querySelector(s);
document.querySelectorAll('.opt').forEach(o => o.onclick = () => {
  const c = o.querySelector('[role=checkbox]'); c.setAttribute('aria-checked', c.getAttribute('aria-checked') !== 'true');
  $('#save').disabled = !document.querySelector('.opt [aria-checked=true]'); });
$('#save').onclick = () => $('#pref').remove();
$('#toEmail').onclick = () => { $('#mobile').hidden = true; $('#email').hidden = false; };
const post = (url, body) => fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
$('#sendCode').onclick = async () => {
  const r = await post('/api/send-code', {email: $('#email input').value});
  if (r.ok) { $('#email').hidden = true; $('#code').hidden = false; }
};
$('#verify').onclick = async () => {
  const code = [...document.querySelectorAll('#code input')].map(i => i.value).join('');
  const r = await post('/api/verify', {code});
  if (r.ok) location.href = '/members'; else $('#err').textContent = 'That code is not right.';
};
</script>""")


GATE = """<body><div id="gate" role="dialog" style="position:fixed;inset:0;background:#fff;z-index:99">
<p>Are you 18 or older?</p><button id="yes">Yes, I am</button><button>Subscribe for 99</button>
<script>document.getElementById('yes').onclick=()=>{document.cookie='gate=ok; path=/';document.getElementById('gate').remove()}</script>
</div>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def _cookies(self) -> dict[str, str]:
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return {k: v.value for k, v in c.items()}

    def _send(self, code: int, body: str = "", headers: dict[str, str] | None = None) -> None:
        if state.icon_tab:
            body = body.replace('<button id="toEmail">Email</button>', '<button id="toEmail">✉</button>')
        if state.gate and "<body>" in body:
            body = body.replace("<main>", "<main><button id='wave'>Wave</button><p id='waved'></p>"
                                "<script>document.getElementById('wave').onclick=()=>{document.getElementById('waved').textContent='Hi!'}</script>", 1)
            if self._cookies().get("gate") != "ok":
                body = body.replace("<body>", GATE, 1)
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, to: str, cookie: str | None = None) -> None:
        h = {"Location": to}
        if cookie:
            h["Set-Cookie"] = cookie
        self._send(302, "", h)

    def _signed_in(self) -> bool:
        return self._cookies().get("sid") in state.sessions

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, page("Welcome", "<p>A demo site with a members area.</p>", self._signed_in()))
        if path == "/login":
            if self._signed_in():
                return self._redirect("/members")
            if state.app_style:
                return self._send(200, APP_LOGIN)
            return self._send(200, login_form(step="user" if state.two_step else "both"))
        if path == "/otp":
            return self._send(200, OTP_FORM) if self._cookies().get("pending") in state.pending else self._redirect("/login")
        if path in ("/members", "/orders"):
            if not self._signed_in():
                return self._redirect("/login")
            body = ("<p>Signed in as demo@example.com.</p><button id='hi'>Say hello</button><p id='out'></p>"
                    "<script>document.getElementById('hi').onclick=()=>{document.getElementById('out').textContent='Hello!'}</script>"
                    if path == "/members" else "<ul><li>Order 1001: shipped</li><li>Order 1002: on its way</li></ul>")
            return self._send(200, page("Members" if path == "/members" else "Your orders", body, True))
        if path == "/logout":
            state.sessions.discard(self._cookies().get("sid", ""))
            return self._redirect("/", "sid=; Max-Age=0; Path=/")
        if path == "/favicon.ico":
            return self._send(204)
        return self._send(404, page("Not found", ""))

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode()
        path = urlparse(self.path).path
        if path == "/api/send-code":
            state.login_posts += 1
            if json.loads(raw).get("email") != USER:
                return self._send(400)
            token = pysecrets.token_hex(8)
            state.pending.add(token)
            return self._send(200, "{}", {"Set-Cookie": f"pending={token}; Path=/; HttpOnly"})
        if path == "/api/verify":
            state.otp_posts += 1
            pending = self._cookies().get("pending")
            if pending not in state.pending or not code_ok(json.loads(raw).get("code", "")):
                return self._send(400)
            state.pending.discard(pending)
            sid = pysecrets.token_hex(16)
            state.sessions.add(sid)
            return self._send(200, "{}", {"Set-Cookie": f"sid={sid}; Path=/; HttpOnly"})
        form = {k: v[0] for k, v in parse_qs(raw).items()}
        if path == "/login":
            if "password" not in form:  # step 1 of a two-step login
                return self._send(200, login_form(step="password"))
            state.login_posts += 1
            if form.get("username") != USER or form.get("password") != PASSWORD:
                return self._send(200, login_form("Wrong email or password.", step="both"))
            token = pysecrets.token_hex(8)
            state.pending.add(token)
            return self._redirect("/otp", f"pending={token}; Path=/; HttpOnly")
        if path == "/otp":
            state.otp_posts += 1
            pending = self._cookies().get("pending")
            if pending not in state.pending or not code_ok(form.get("code", "")):
                return self._send(200, OTP_FORM.replace("<form", '<p role="alert">That code is not right.</p><form'))
            state.pending.discard(pending)
            sid = pysecrets.token_hex(16)
            state.sessions.add(sid)
            return self._redirect("/members", f"sid={sid}; Path=/; HttpOnly")
        return self._send(404)


def serve(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f"demo login site on http://127.0.0.1:{port}  (user {USER}, TOTP secret {TOTP_SECRET})")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
