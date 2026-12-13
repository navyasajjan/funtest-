import { useState } from "react";

import { workspaceApi } from "../../api/workspace";
import { Card } from "../../components/ui/Card";
import type { Ws } from "./WorkspacePage";

const REPORTS = [
  { which: "discovery", title: "Discovery report", sub: "What exploring found: screens, elements, journeys and what each press proved." },
  { which: "functional", title: "Functional report", sub: "How the tests went: results per level, failures with their pictures." },
] as const;
const FORMATS = [["html", "Open"], ["pdf", "PDF"], ["json", "JSON"], ["csv", "CSV"]] as const;

/** Both reports in four formats, for the whole app or one run. */
export function Reports({ ws }: { ws: Ws }) {
  const [runId, setRunId] = useState<number | undefined>();
  return (
    <Card title="Reports" actions={
        <select className="input" aria-label="Run" value={runId ?? ""} onChange={(e) => setRunId(Number(e.target.value) || undefined)}>
          <option value="">Latest of everything</option>
          {ws.runs.map((r) => <option key={r.id} value={r.id}>Run {r.id}</option>)}
        </select>}>
        <div className="grid">
          {REPORTS.map((r) => (
            <div key={r.which} className="site">
              <div><h3>{r.title}</h3><p className="small muted">{r.sub}</p></div>
              <div className="row">
                {FORMATS.map(([ext, label]) => (
                  <a key={ext} className={`btn btn-sm${ext === "html" ? " btn-primary" : ""}`} href={workspaceApi.reportUrl(ws.projectId, ws.appId, r.which, ext, runId)}
                     {...(ext === "html" ? { target: "_blank", rel: "noreferrer" } : { download: "" })}>{label}</a>
                ))}
              </div>
            </div>
          ))}
        </div>
    </Card>
  );
}
