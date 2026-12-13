import { useId, useState, type FormEvent } from "react";

import { appsApi } from "../../api/apps";
import type { TestCase } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";
import { parseCaseForm, type CaseFormFields } from "./caseForm";

interface Props {
  projectId: number;
  appId: number;
  startUrl: string;
  existing?: TestCase;          // edit this case; without it, write a new one
  onSaved: () => void;
  onCancel: () => void;
}

function JsonBox({ label, value, onChange, error, hint }: { label: string; value: string; onChange: (v: string) => void; error?: string; hint?: string }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea id={id} className="mono" rows={8} value={value} spellCheck={false} aria-invalid={error ? true : undefined}
                aria-describedby={`${id}-msg`} onChange={(e) => onChange(e.target.value)} />
      <span id={`${id}-msg`} className={error ? "field-error" : "field-hint"}>{error ?? hint}</span>
    </div>
  );
}

export function CaseEditor({ projectId, appId, startUrl, existing, onSaved, onCancel }: Props) {
  const [f, setF] = useState<CaseFormFields>(() => ({
    title: existing?.title ?? "",
    priority: String(existing?.priority ?? 2),
    suites: (existing?.suites ?? ["regression"]).join(", "),
    steps: JSON.stringify(existing?.steps ?? [{ do: "goto", url: startUrl }], null, 2),
    expected: JSON.stringify(existing?.expected ?? {}, null, 2),
  }));
  const [errors, setErrors] = useState<Partial<Record<keyof CaseFormFields | "form", string>>>({});
  const [busy, setBusy] = useState(false);
  const set = (k: keyof CaseFormFields) => (v: string) => setF((cur) => ({ ...cur, [k]: v }));

  async function save(ev: FormEvent) {
    ev.preventDefault();
    const r = parseCaseForm(f);
    if (!r.ok) return setErrors(r.errors);
    setErrors({});
    setBusy(true);
    try {
      if (existing) await appsApi.updateCase(projectId, appId, existing.id, r.body);
      else await appsApi.createCase(projectId, appId, r.body);
      onSaved();
    } catch (e) {
      setErrors({ form: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form site" onSubmit={save} noValidate aria-label={existing ? "Edit test case" : "New test case"}>
      <h3>{existing ? "Edit test" : "Write a test"}</h3>
      {existing && existing.source !== "user" && (
        <p className="small muted">Changing steps or expectations makes this test yours: exploring will not update it any more.</p>
      )}
      <Field label="Title" value={f.title} onChange={(e) => set("title")(e.target.value)} error={errors.title} />
      <div className="row">
        <Field label="Priority" value={f.priority} onChange={(e) => set("priority")(e.target.value)} error={errors.priority} hint="1 high · 3 low" inputMode="numeric" />
        <Field label="Suites" value={f.suites} onChange={(e) => set("suites")(e.target.value)} error={errors.suites} hint="comma-separated, e.g. smoke, regression" />
      </div>
      <JsonBox label="Steps" value={f.steps} onChange={set("steps")} error={errors.steps}
               hint='goto {url} · click {target} · fill {target, value} · press {target, key}. target = {"css": "#id"} or {"role": "button", "name": "Save"}' />
      <JsonBox label="Expected" value={f.expected} onChange={set("expected")} error={errors.expected}
               hint='Any of: status_ok, url_template, tab_selected, dom_changes, text_contains. Health checks always run.' />
      {errors.form && <div className="alert" role="alert">{errors.form}</div>}
      <div className="row">
        <Button type="submit" variant="primary" busy={busy}>{existing ? "Save" : "Add test"}</Button>
        <Button onClick={onCancel} disabled={busy}>Cancel</Button>
      </div>
    </form>
  );
}
