import { useState, type FormEvent } from "react";

import { loginsApi } from "../../api/logins";
import type { Environment, LoginInfo, OtpMethod } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";
import { Pill } from "../../components/ui/Pill";
import { ErrorBox, Loading } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";

const OTP_CHOICES: { value: OtpMethod; label: string; hint: string }[] = [
  { value: "none", label: "No code", hint: "Username and password are enough." },
  { value: "manual", label: "I'll type it", hint: "When the site sends a code, a box appears here for you to type it." },
  { value: "totp", label: "Authenticator app", hint: "Paste the secret the site showed when 2-step login was set up; codes are made for you." },
];

interface Props { projectId: number; env: Environment; busy: boolean; onLogIn: () => void }

/** A site's login: shown as one calm line; the form opens only when asked. Secrets are write-only. */
export function LoginSection({ projectId, env, busy, onLogIn }: Props) {
  const info = useAsync(() => loginsApi.get(projectId, env.id), [projectId, env.id]);
  const [editing, setEditing] = useState(false);

  if (info.error) return <ErrorBox error={info.error} onRetry={info.reload} />;
  if (info.data === undefined) return <Loading what="Loading login" />;
  const login = info.data;

  if (editing) {
    return <LoginForm projectId={projectId} env={env} current={login} onCancel={() => setEditing(false)}
                      onSaved={() => { setEditing(false); info.reload(); }} />;
  }
  return (
    <div className="row small">
      {login ? (
        <>
          <span className="muted">Signs in as <b style={{ color: "var(--text)" }}>{login.username}</b>
            {login.otp_method === "manual" ? " · you type the code" : login.otp_method === "totp" ? " · codes from the authenticator" : ""}</span>
          {login.session_saved_at ? <Pill tone="pass" title={`Saved ${new Date(login.session_saved_at).toLocaleString()}`}>Signed in</Pill>
            : <Pill tone="idle">Not signed in yet</Pill>}
          <span style={{ flex: 1 }} />
          <Button variant="ghost" className="btn-sm" disabled={busy || !env.approved} onClick={onLogIn}>Log in now</Button>
          <Button variant="ghost" className="btn-sm" onClick={() => setEditing(true)}>Change</Button>
        </>
      ) : (
        <>
          <span className="muted">Public pages only.</span>
          <Button variant="ghost" className="btn-sm" onClick={() => setEditing(true)}>Add a login</Button>
        </>
      )}
    </div>
  );
}

function LoginForm({ projectId, env, current, onCancel, onSaved }: {
  projectId: number; env: Environment; current: LoginInfo | null;
  onCancel: () => void; onSaved: () => void;
}) {
  const [loginUrl, setLoginUrl] = useState(current?.login_url ?? new URL("/login", env.base_url).toString());
  const [username, setUsername] = useState(current?.username ?? "");
  const [password, setPassword] = useState("");
  const [clicks, setClicks] = useState((current?.before_clicks ?? []).join(", "));
  const [otp, setOtp] = useState<OtpMethod>(current?.otp_method ?? "none");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [removing, setRemoving] = useState(false);

  async function save(ev: FormEvent) {
    ev.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await loginsApi.save(projectId, env.id, { login_url: loginUrl.trim(), username: username.trim(), otp_method: otp,
        ...(password ? { password } : {}),
        before_clicks: clicks.split(",").map((c) => c.trim()).filter(Boolean),
        ...(otp === "totp" ? { otp_secret: secret.trim() } : {}) });
      setPassword(""); setSecret("");
      onSaved();
    } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  async function remove() {
    setBusy(true);
    try { await loginsApi.remove(projectId, env.id); onSaved(); } catch (e) { setErr(e); setBusy(false); }
  }

  // no password is fine: some sites only send a code, and when editing an empty box keeps the saved one
  const ready = loginUrl.trim() && username.trim() && (otp !== "totp" || secret.trim());
  return (
    <form className="form" onSubmit={save} noValidate aria-label="Login">
      <p className="small muted">Saved encrypted. The password is never shown again, and codes you type are never stored.
        Use a test account, not a personal one.</p>
      <Field label="Login page" value={loginUrl} onChange={(e) => setLoginUrl(e.target.value)} />
      <div className="row">
        <Field label="Username or email" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
        <Field label={current?.password_set ? "New password (optional)" : "Password (optional)"} type="password" value={password} onChange={(e) => setPassword(e.target.value)}
               autoComplete="new-password" hint={current?.password_set ? "Leave empty to keep the saved one." : "Leave empty if the site only sends a code."} />
      </div>
      <Field label="Before the form, press (optional)" value={clicks} onChange={(e) => setClicks(e.target.value)}
             hint="Words on the buttons to press first, in order, separated by commas. For example a pop-up and a tab: Telugu, Save Preference, Email" />
      <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="small" style={{ fontWeight: 500, marginBottom: ".35rem" }}>One-time code</legend>
        <div className="chips" role="radiogroup">
          {OTP_CHOICES.map((c) => (
            <button type="button" key={c.value} role="radio" aria-checked={otp === c.value} aria-pressed={otp === c.value}
                    className="chip" onClick={() => setOtp(c.value)}>{c.label}</button>
          ))}
        </div>
        <span className="field-hint">{OTP_CHOICES.find((c) => c.value === otp)!.hint}</span>
      </fieldset>
      {otp === "totp" && <Field label="Authenticator secret" type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" />}
      {err != null && <ErrorBox error={err} />}
      <div className="row">
        <Button type="submit" variant="primary" busy={busy} disabled={!ready}>Save login</Button>
        <Button variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button>
        <span style={{ flex: 1 }} />
        {current && (removing
          ? <><span className="small" style={{ color: "var(--fail-fg)" }}>Forget this login and its session?</span>
              <Button className="btn-danger btn-sm" onClick={remove} disabled={busy}>Yes, forget it</Button>
              <Button variant="ghost" className="btn-sm" onClick={() => setRemoving(false)}>Keep</Button></>
          : <Button variant="ghost" className="btn-danger btn-sm" onClick={() => setRemoving(true)}>Forget login</Button>)}
      </div>
    </form>
  );
}
