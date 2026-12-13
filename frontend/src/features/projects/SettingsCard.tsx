import { useState, type FormEvent } from "react";

import { projectsApi } from "../../api/projects";
import type { AiMode, Project, ProjectSettings, SafetyMode } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Field } from "../../components/ui/Field";
import { ErrorBox } from "../../components/ui/StateViews";

const AI: { value: AiMode; label: string; hint: string }[] = [
  { value: "off", label: "Off", hint: "Only fixed rules write and judge the tests. Nothing is sent to an AI." },
  { value: "text", label: "Names only", hint: "The AI sees page titles and button names (never logins or passwords) and suggests extra tests." },
  { value: "screens", label: "Names and screenshots", hint: "Also looks at screenshots to double-check passes. It can only flag a doubt, never turn a failure into a pass." },
];
const SAFETY: { value: SafetyMode; label: string; hint: string }[] = [
  { value: "read_only", label: "Look, don't change", hint: "Never fills in or submits forms." },
  { value: "full", label: "Full", hint: "May try forms too. Use only on a test site with test data." },
];

function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string; hint: string }[]; onChange: (v: T) => void }) {
  return (
    <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className="small" style={{ fontWeight: 500, marginBottom: ".35rem" }}>{label}</legend>
      <div className="chips" role="radiogroup">
        {options.map((o) => (
          <button type="button" key={o.value} role="radio" aria-checked={value === o.value} aria-pressed={value === o.value} className="chip"
                  onClick={() => onChange(o.value)}>{o.label}</button>
        ))}
      </div>
      <span className="field-hint">{options.find((o) => o.value === value)?.hint}</span>
    </fieldset>
  );
}

export function SettingsCard({ project, onSaved }: { project: Project; onSaved: (p: Project) => void }) {
  const [s, setS] = useState<ProjectSettings>(project.settings);
  const [words, setWords] = useState(project.settings.never_click.join(", "));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const set = <K extends keyof ProjectSettings>(k: K, v: ProjectSettings[K]) => { setS((cur) => ({ ...cur, [k]: v })); setSaved(false); };
  const num = (k: "max_pages" | "max_minutes" | "retention_days" | "ai_budget_usd") => (e: React.ChangeEvent<HTMLInputElement>) => set(k, Number(e.target.value));

  async function save(ev: FormEvent) {
    ev.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const never_click = words.split(",").map((w) => w.trim()).filter(Boolean);
      const p = await projectsApi.update(project.id, { settings: { ...s, never_click } });
      onSaved(p);
      setSaved(true);
    } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  return (
    <Card title="Settings" subtitle="How carefully this project's websites and apps are tested.">
      <form className="form" onSubmit={save} noValidate>
        <Choice label="Changes allowed" value={s.safety_mode} options={SAFETY} onChange={(v) => set("safety_mode", v)} />
        <Field label="Never press" value={words} onChange={(e) => { setWords(e.target.value); setSaved(false); }}
               hint="Buttons and links whose name contains one of these words are never pressed. Comma-separated." />
        <Choice label="AI help" value={s.ai_mode} options={AI} onChange={(v) => set("ai_mode", v)} />
        {s.ai_mode !== "off" && (
          <Field label="AI budget per run (US dollars)" type="number" min={0.05} max={50} step={0.05} value={s.ai_budget_usd ?? 1}
                 onChange={num("ai_budget_usd")} hint="AI calls stop once this is spent; testing carries on." />
        )}
        <div className="row">
          <Field label="Pages per exploration" type="number" min={1} max={10000} value={s.max_pages} onChange={num("max_pages")} />
          <Field label="Minutes per run" type="number" min={1} max={600} value={s.max_minutes} onChange={num("max_minutes")} />
          <Field label="Keep evidence (days)" type="number" min={1} max={365} value={s.retention_days} onChange={num("retention_days")} />
        </div>
        {err != null && <ErrorBox error={err} />}
        <div className="row">
          <Button type="submit" variant="primary" busy={busy}>Save settings</Button>
          {saved && <span className="small muted" role="status">Saved.</span>}
        </div>
      </form>
    </Card>
  );
}
