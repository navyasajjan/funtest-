import { useState, type FormEvent } from "react";

import { appsApi } from "../../api/apps";
import { ApiError } from "../../api/http";
import type { App } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";

/** Same rule as the backend (app/apps/schemas.py): https, or plain http only on this machine. */
export function urlProblem(raw: string): string | null {
  let u: URL;
  try { u = new URL(raw.trim()); } catch { return "Enter the full address, like https://example.com"; }
  if (u.protocol !== "https:" && u.protocol !== "http:") return "Use an http(s) address.";
  if (u.username || u.password) return "Put logins in the login settings, never in the address.";
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(u.hostname);
  if (u.protocol === "http:" && !local) return "Use https (plain http only for localhost).";
  return null;
}

export function AddAppForm({ projectId, onAdded, onCancel }: { projectId: number; onAdded: (a: App) => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<{ name?: string; url?: string; form?: string }>({});

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    const e: typeof errors = {};
    if (!name.trim()) e.name = "Name the app, e.g. “Website”.";
    const bad = urlProblem(url);
    if (bad) e.url = bad;
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    try {
      onAdded(await appsApi.create(projectId, { name: name.trim(), description: description.trim(), environment: { base_url: url.trim() } }));
    } catch (err) {
      setErrors(err instanceof ApiError && err.status === 409 ? { name: "This project already has an app with that name." }
        : { form: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form" onSubmit={submit} noValidate>
      <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} placeholder="e.g. Main website" autoFocus />
      <Field label="Website address" value={url} onChange={(e) => setUrl(e.target.value)} error={errors.url}
             placeholder="https://staging.example.com" hint="Start page of the site to test. Use a staging site when you can." />
      <Field label="What does it do? (optional)" value={description} onChange={(e) => setDescription(e.target.value)} />
      {errors.form && <div className="alert" role="alert">{errors.form}</div>}
      <div className="row">
        <Button type="submit" variant="primary" busy={busy}>Add website</Button>
        <Button onClick={onCancel} disabled={busy}>Cancel</Button>
      </div>
    </form>
  );
}
