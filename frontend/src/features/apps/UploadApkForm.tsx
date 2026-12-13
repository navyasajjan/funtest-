import { useState, type FormEvent } from "react";

import type { App } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";

const MAX_MB = 500;

/** Upload an APK with a progress bar. XMLHttpRequest, not fetch: only XHR reports upload progress. */
function uploadApk(projectId: number, name: string, description: string, file: File, onProgress: (pct: number) => void): Promise<App> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    const q = new URLSearchParams({ name, description });
    x.open("POST", `/api/projects/${projectId}/apps/android?${q}`);
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.setRequestHeader("X-FT-Client", "1");
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((100 * e.loaded) / e.total));
    x.onload = () => {
      const body = (() => { try { return JSON.parse(x.responseText); } catch { return null; } })();
      if (x.status >= 200 && x.status < 300) resolve(body as App);
      else reject(new Error(typeof body?.detail === "string" ? body.detail : `Upload failed (${x.status})`));
    };
    x.onerror = () => reject(new Error("The upload was interrupted. Check the connection and try again."));
    x.send(file);
  });
}

export function UploadApkForm({ projectId, onAdded, onCancel }: { projectId: number; onAdded: (a: App) => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [pct, setPct] = useState<number | null>(null);
  const [errors, setErrors] = useState<{ name?: string; file?: string; form?: string }>({});

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    const e: typeof errors = {};
    if (!name.trim()) e.name = "Name the app, e.g. “Android app”.";
    if (!file) e.file = "Choose the APK file.";
    else if (!file.name.toLowerCase().endsWith(".apk")) e.file = "Choose an .apk file.";
    else if (file.size > MAX_MB * 1024 * 1024) e.file = `The file is larger than ${MAX_MB} MB.`;
    setErrors(e);
    if (Object.keys(e).length || !file) return;
    setPct(0);
    try {
      onAdded(await uploadApk(projectId, name.trim(), description.trim(), file, setPct));
    } catch (err) {
      setErrors({ form: err instanceof Error ? err.message : String(err) });
      setPct(null);
    }
  }

  const busy = pct !== null;
  return (
    <form className="form" onSubmit={submit} noValidate>
      <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} placeholder="e.g. Android app" autoFocus />
      <Field label="APK file" type="file" accept=".apk,application/vnd.android.package-archive" error={errors.file}
             hint="Use a test or staging build. It is installed on the connected emulator or phone when it runs."
             onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <Field label="What does it do? (optional)" value={description} onChange={(e) => setDescription(e.target.value)} />
      {busy && (
        <div className="stack" style={{ gap: ".35rem" }}>
          <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${pct}%` }} /></div>
          <span className="small muted">{pct! < 100 ? `Uploading… ${pct}%` : "Checking the file…"}</span>
        </div>
      )}
      {errors.form && <div className="alert" role="alert">{errors.form}</div>}
      <div className="row">
        <Button type="submit" variant="primary" busy={busy}>Upload app</Button>
        <Button variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button>
      </div>
    </form>
  );
}
