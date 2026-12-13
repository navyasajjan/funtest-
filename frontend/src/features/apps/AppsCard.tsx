import { useState } from "react";
import { Link } from "react-router-dom";

import { appsApi } from "../../api/apps";
import type { App } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { AddAppForm } from "./AddAppForm";
import { EnvironmentRow, type RunChoice } from "./EnvironmentRow";
import { LoginSection } from "./LoginSection";
import { UploadApkForm } from "./UploadApkForm";

interface Props {
  projectId: number;
  starting: boolean;
  selectedApp: number | null;
  onSelectApp: (a: App) => void;
  onStart: (choice: RunChoice, envId: number, appId: number) => void;
}

export function AppsCard({ projectId, starting, selectedApp, onSelectApp, onStart }: Props) {
  const apps = useAsync(() => appsApi.list(projectId), [projectId]);
  const [adding, setAdding] = useState<false | "web" | "android">(false);

  return (
    <Card title="Websites and apps" subtitle="What this project tests."
          actions={!adding && (apps.data?.length ?? 0) > 0 && <>
            <Button variant="ghost" onClick={() => setAdding("android")}>Add Android app</Button>
            <Button onClick={() => setAdding("web")}>Add website</Button></>}>
      <div className="stack">
        {adding && (
          <div className="site">
            {adding === "web"
              ? <AddAppForm projectId={projectId} onCancel={() => setAdding(false)} onAdded={(a) => { setAdding(false); apps.reload(); onSelectApp(a); }} />
              : <UploadApkForm projectId={projectId} onCancel={() => setAdding(false)} onAdded={(a) => { setAdding(false); apps.reload(); onSelectApp(a); }} />}
          </div>
        )}
        <Async {...apps} what="Loading websites" isEmpty={(d) => d.length === 0 && !adding}
               empty={<Empty title="Add your first website or app">Give a web address or upload an Android APK; we'll explore it, write the tests and run them.
                 <div style={{ marginTop: ".9rem" }}><Button variant="primary" onClick={() => setAdding("web")}>Add website</Button> <Button variant="ghost" onClick={() => setAdding("android")}>Add Android app</Button></div></Empty>}>
          {(list) => (
            <>
              {list.map((a) => a.environments.map((e) => (
                <div key={e.id} className={`site${a.id === selectedApp ? " selected" : ""}`}>
                  <div className="site-head">
                    <div>
                      <button className="site-name" onClick={() => onSelectApp(a)} aria-pressed={a.id === selectedApp}>{a.name}</button>
                      <div className="site-url">{a.kind === "android"
                        ? `Android app · ${e.package ?? "package known after the first run"}${e.apk_size ? ` · ${(e.apk_size / 1048576).toFixed(1)} MB` : ""}`
                        : e.base_url}</div>
                    </div>
                    <div className="row">
                      <Link className="btn btn-ghost btn-sm" to={`/projects/${projectId}/apps/${a.id}`}>Open workspace</Link>
                      {e.mode === "read_only" && <Pill tone="idle" title="Never submits forms">Look, don't change</Pill>}
                      {e.approved ? <Pill tone="pass" title={e.approved_note ?? ""}>Permission recorded</Pill> : <Pill tone="warn">Needs permission</Pill>}
                    </div>
                  </div>
                  <EnvironmentRow projectId={projectId} env={e} busy={starting} onApproved={apps.reload}
                                  onStart={(c, envId) => { onSelectApp(a); onStart(c, envId, a.id); }} />
                  {a.kind === "web" && <LoginSection projectId={projectId} env={e} busy={starting}
                                onLogIn={() => { onSelectApp(a); onStart({ kind: "login" }, e.id, a.id); }} />}
                </div>
              )))}
            </>
          )}
        </Async>
      </div>
    </Card>
  );
}
