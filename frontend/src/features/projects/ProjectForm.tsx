import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/http";
import { projectsApi } from "../../api/projects";
import type { Project } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";
import { SLUG_RE, slugify } from "./slugify";

interface Props {
  onCreated: (p: Project) => void;
  onCancel: () => void;
}

export function ProjectForm({ onCreated, onCancel }: Props) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<{ name?: string; slug?: string; form?: string }>({});

  const effectiveSlug = slugTouched ? slug : slugify(name);

  function validate() {
    const e: typeof errors = {};
    if (!name.trim()) e.name = "Give the project a name.";
    if (!SLUG_RE.test(effectiveSlug)) e.slug = "Lowercase letters, numbers and single dashes only.";
    return e;
  }

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    const e = validate();
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    try {
      onCreated(await projectsApi.create({ name: name.trim(), slug: effectiveSlug, description: description.trim() }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setErrors({ slug: "This short name is already used by another project." });
      else setErrors({ form: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form" onSubmit={submit} noValidate>
      <Field label="Project name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name}
             placeholder="e.g. YuppTV" autoFocus maxLength={120} />
      <Field label="Short name" value={effectiveSlug} error={errors.slug} maxLength={60}
             hint="Used in links and folders. Filled in from the name."
             onChange={(e) => { setSlugTouched(true); setSlug(e.target.value); }} />
      <Field label="What is this app? (optional)" value={description} onChange={(e) => setDescription(e.target.value)}
             hint="e.g. OTT app: users log in, browse movies, watch with subtitles." maxLength={2000} />
      {errors.form && <div className="alert" role="alert">{errors.form}</div>}
      <div className="row">
        <Button type="submit" variant="primary" busy={busy}>Create project</Button>
        <Button onClick={onCancel} disabled={busy}>Cancel</Button>
      </div>
      <p className="small muted">New projects start safe: AI off, read-only, never presses delete / pay / logout.</p>
    </form>
  );
}
