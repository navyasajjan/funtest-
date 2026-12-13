import { useState, type FormEvent } from "react";

import { loginsApi } from "../../api/logins";
import { Button } from "../../components/ui/Button";
import { ErrorBox } from "../../components/ui/StateViews";

/** Shown while a run waits for a one-time code. The code goes straight to the run and is never stored. */
export function OtpPrompt({ projectId, runId, prompt }: { projectId: number; runId: number; prompt: string }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const valid = /^[0-9A-Za-z]{4,10}$/.test(code.trim());

  async function send(ev: FormEvent) {
    ev.preventDefault();
    setBusy(true);
    setErr(null);
    try { await loginsApi.sendCode(projectId, runId, code.trim()); setSent(true); setCode(""); } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  return (
    <form className="notice" onSubmit={send} aria-label="One-time code">
      <span><b>The site sent a one-time code.</b> {sent ? "Sent. Checking it…" : prompt}</span>
      {!sent && (
        <>
          <input className="input" inputMode="numeric" autoComplete="one-time-code" autoFocus aria-label="One-time code"
                 value={code} onChange={(e) => setCode(e.target.value)} style={{ width: "9rem", letterSpacing: ".2em" }} />
          <Button type="submit" variant="primary" busy={busy} disabled={!valid}>Send code</Button>
        </>
      )}
      {err != null && <div style={{ flexBasis: "100%" }}><ErrorBox error={err} /></div>}
    </form>
  );
}
