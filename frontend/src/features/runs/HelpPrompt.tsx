import { useState, type FormEvent } from "react";

import { runsApi } from "../../api/runs";
import type { HelpPayload } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { ErrorBox } from "../../components/ui/StateViews";

/** Shown when a run is stuck on a screen: the person picks what to press. The answer is remembered for this app,
 *  so the same screen is never asked about again. */
export function HelpPrompt({ projectId, runId, help }: { projectId: number; runId: number; help: HelpPayload }) {
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);

  async function send(answer: string, label: string) {
    setBusy(true);
    setErr(null);
    try { await runsApi.help(projectId, runId, answer); setSent(label); } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  function typed(ev: FormEvent) {
    ev.preventDefault();
    if (words.trim()) void send(words.trim(), words.trim());
  }

  if (sent) return <div className="notice" role="status"><span>Pressing <b>{sent}</b>… I'll remember this for next time.</span></div>;

  return (
    <div className="notice help-prompt" role="group" aria-label="The run needs your help">
      <span><b>{help.prompt}</b> Pick it below, and I'll remember it for this app.</span>
      {help.has_screen && (
        <img className="help-shot" src={`${runsApi.helpScreenUrl(projectId, runId)}?t=${runId}`} alt="The screen the run is stuck on" />
      )}
      {help.choices.length > 0 && (
        <div className="chips" role="group" aria-label="Things on this screen">
          {help.choices.map((c) => (
            <button key={c.id} type="button" className="chip" disabled={busy} onClick={() => send(c.id, c.name)}>{c.name}</button>
          ))}
        </div>
      )}
      <form className="row" onSubmit={typed} style={{ flexBasis: "100%" }}>
        <input className="input" placeholder="Or type the words on the button" aria-label="Words on the button"
               value={words} onChange={(e) => setWords(e.target.value)} style={{ flex: 1, minWidth: "12rem" }} />
        <Button type="submit" variant="primary" busy={busy} disabled={!words.trim()}>Press it</Button>
        <Button variant="ghost" disabled={busy} onClick={() => send("skip", "nothing (skipped)")}>Skip</Button>
      </form>
      {err != null && <div style={{ flexBasis: "100%" }}><ErrorBox error={err} /></div>}
    </div>
  );
}
