import { useSearchParams } from "react-router-dom";

import { resultsApi } from "../../api/results";
import type { Evidence } from "../../api/types";
import { workspaceApi } from "../../api/workspace";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { ResultBadge } from "../results/ResultBadge";
import type { Ws } from "./WorkspacePage";

const TYPES: Record<Evidence["type"], string> = { screenshot: "Pictures", video: "Videos", trace: "Traces", console: "Page logs", network: "Network" };

/** Every saved picture, video, trace and log of this app's tests; filter by kind and run. */
export function EvidenceGallery({ ws }: { ws: Ws }) {
  const [params, setParams] = useSearchParams();
  const type = params.get("type") ?? "", runId = Number(params.get("run")) || undefined;
  const ev = useAsync(() => workspaceApi.evidence(ws.projectId, ws.appId, { type: type || undefined, run_id: runId }), [ws.projectId, ws.appId, type, runId, ws.refreshKey]);
  const set = (k: string, v: string) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n); };

  return (
    <Card title="Screenshots and evidence" subtitle="What each test saved while it ran.">
      <div className="stack">
        <div className="row">
          <div className="chips" role="group" aria-label="Kind" style={{ flex: 1 }}>
            <button className="chip" aria-pressed={!type} onClick={() => set("type", "")}>All</button>
            {Object.entries(TYPES).map(([k, label]) => <button key={k} className="chip" aria-pressed={type === k} onClick={() => set("type", k)}>{label}</button>)}
          </div>
          <select className="input" aria-label="Run" value={runId ?? ""} onChange={(e) => set("run", e.target.value)}>
            <option value="">Every run</option>
            {ws.runs.map((r) => <option key={r.id} value={r.id}>Run {r.id}</option>)}
          </select>
        </div>
        <Async {...ev} what="Loading evidence" isEmpty={(d) => d.length === 0} empty={<Empty>Nothing saved yet.</Empty>}>
          {(list) => (
            <div className="gallery">
              {list.map((e) => {
                const url = resultsApi.evidenceUrl(ws.projectId, e.id);
                const caption = `${e.title}${e.step_n != null ? `, step ${e.step_n}` : ""}`;
                return (
                  <figure key={e.id} className="gallery-item">
                    {e.type === "screenshot" ? <a href={url} target="_blank" rel="noreferrer"><img loading="lazy" src={url} alt={caption} /></a>
                      : e.type === "video" ? <video controls preload="metadata" src={url} aria-label={caption} />
                      : <a className="btn btn-sm" href={url} download>Download {TYPES[e.type].toLowerCase()}</a>}
                    <figcaption className="small"><b>{caption}</b>
                      <div className="row"><ResultBadge status={e.status} /><span className="muted">run {e.run_id}</span></div></figcaption>
                  </figure>
                );
              })}
            </div>
          )}
        </Async>
      </div>
    </Card>
  );
}
