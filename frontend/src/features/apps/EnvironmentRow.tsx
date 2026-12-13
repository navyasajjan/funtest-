import { useRef, useState, type FormEvent } from "react";

import { appsApi } from "../../api/apps";
import type { Environment } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { ErrorBox } from "../../components/ui/StateViews";
import { LEVEL, SELECTABLE_LEVELS } from "../results/labels";

export type RunChoice = { kind: "discover" | "execute" | "full" | "login" | "levels"; suite?: string; levels?: number[]; caseIds?: number[] };

interface Props {
  projectId: number;
  env: Environment;
  busy: boolean;
  onStart: (choice: RunChoice, envId: number) => void;
  onApproved: () => void;
}

const MORE: { choice: RunChoice; label: string; hint: string }[] = [
  { choice: { kind: "full" }, label: "Explore and test", hint: "Both steps in one go: explore, then run every test" },
  { choice: { kind: "execute", suite: "smoke" }, label: "Quick check", hint: "Only the most important tests, in a minute or two" },
  { choice: { kind: "execute", suite: "failed" }, label: "Re-test failures", hint: "Only what failed or was unclear last time: quick after a fix" },
  { choice: { kind: "execute", suite: "regression" }, label: "Run all tests again", hint: "Every test, without exploring first" },
];

/** One site of an app: one clear main action, the rest tucked in a menu. Runs only after permission is recorded. */
export function EnvironmentRow({ projectId, env, busy, onStart, onApproved }: Props) {
  const [approving, setApproving] = useState(false);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const menu = useRef<HTMLDetailsElement>(null);

  async function approve(ev: FormEvent) {
    ev.preventDefault();
    setSaving(true);
    setErr(null);
    try {
      await appsApi.approve(projectId, env.id, note.trim());
      onApproved();
    } catch (e) {
      setErr(e);
    } finally {
      setSaving(false);
    }
  }

  function pick(c: RunChoice) {
    menu.current?.removeAttribute("open");
    onStart(c, env.id);
  }

  if (!env.approved) {
    return (
      <div className="stack">
        {approving ? (
          <form className="row" onSubmit={approve}>
            <input className="input" style={{ flex: 1, minWidth: 260 }} autoFocus value={note} onChange={(e) => setNote(e.target.value)}
                   aria-label="Who gave permission, and where" placeholder="Who said yes, and where? e.g. email from Ravi, 12 Dec" />
            <Button type="submit" variant="primary" busy={saving} disabled={note.trim().length < 5}>Save</Button>
            <Button variant="ghost" onClick={() => setApproving(false)} disabled={saving}>Cancel</Button>
          </form>
        ) : (
          <div className="notice">
            <span>Testing opens every page and presses buttons, so it needs the site owner's permission first.</span>
            <Button onClick={() => setApproving(true)}>Record permission</Button>
          </div>
        )}
        {err != null && <ErrorBox error={err} />}
      </div>
    );
  }

  return (
    <div className="stack" style={{ gap: ".5rem" }}>
    <div className="row">
      <Button variant="primary" disabled={busy} onClick={() => pick({ kind: "discover" })}
              title="Step 1: find the pages and write the tests. Step 2: pick tests on the Tests tab and run them.">Explore</Button>
      <details className="menu" ref={menu}>
        <summary className="btn" aria-label="More ways to run">More ▾</summary>
        <div className="menu-list" role="menu">
          {MORE.map((m) => (
            <button key={m.label} role="menuitem" className="menu-item" disabled={busy} onClick={() => pick(m.choice)}>
              {m.label}<small>{m.hint}</small>
            </button>
          ))}
        </div>
      </details>
    </div>
    <div className="row" role="group" aria-label="Test one level at a time">
      {SELECTABLE_LEVELS.map((n) => (
        <Button key={n} disabled={busy} title={`Explore and test only level ${n}: ${LEVEL[n].toLowerCase()}`}
                onClick={() => pick({ kind: "levels", levels: [n] })}>Run Level {n}</Button>
      ))}
      <Button disabled={busy} title="Levels 1, 2 and 3 one after another, each with its own results"
              onClick={() => pick({ kind: "levels", levels: [...SELECTABLE_LEVELS] })}>Run all levels</Button>
    </div>
    </div>
  );
}
