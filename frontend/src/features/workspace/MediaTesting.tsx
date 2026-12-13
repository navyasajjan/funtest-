import { appsApi } from "../../api/apps";
import { resultsApi } from "../../api/results";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { EvidenceLinks } from "../results/ResultsPanel";
import { ResultBadge } from "../results/ResultBadge";
import { RerunButton } from "./bits";
import { preset } from "./presets";
import type { Ws } from "./WorkspacePage";

/** Every video test with its latest result: what was checked, what happened, and the evidence. */
export function MediaTesting({ ws }: { ws: Ws }) {
  const data = useAsync(async () => {
    const cases = (await appsApi.cases(ws.projectId, ws.appId)).filter((c) => c.kind === "media");
    const runIds = [...new Set(cases.map((c) => c.last_run_id).filter((id): id is number => id != null))];
    const byRun = await Promise.all(runIds.map((id) => resultsApi.forRun(ws.projectId, id).then((r) => [id, r.results] as const)));
    const latest = new Map(byRun.map(([id, rs]) => [id, new Map(rs.map((r) => [r.key, r]))]));
    return cases.map((c) => ({ c, r: c.last_run_id ? latest.get(c.last_run_id)?.get(c.key) : undefined }));
  }, [ws.projectId, ws.appId, ws.refreshKey]);
  const can = !!ws.env && !ws.running;

  return (
    <Card title="Video and audio" subtitle="Does each video start, show a picture, keep playing, have sound and subtitles."
          actions={<>
            <Button variant="primary" disabled={!can} busy={ws.starting} onClick={() => ws.start(preset("videos"))}>Rerun all videos</Button>
            <Button disabled={!can} onClick={() => ws.start(preset("audio"))}>Audio only</Button>
            <Button disabled={!can} onClick={() => ws.start(preset("subtitles"))}>Subtitles only</Button></>}>
      <Async {...data} what="Loading video tests" isEmpty={(d) => d.length === 0} empty={<Empty>No videos found yet. Explore the app first.</Empty>}>
        {(rows) => (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Video</th><th>Result</th><th>What happened</th><th /></tr></thead>
              <tbody>{rows.map(({ c, r }) => (
                <tr key={c.id}>
                  <td><b>{c.title}</b>{c.last_run_id && <div className="sub">run {c.last_run_id}</div>}</td>
                  <td>{c.last_status ? <ResultBadge status={c.last_status} /> : <span className="muted small">Not run yet</span>}</td>
                  <td>{r ? <>{r.actual}{r.reason && <div className="sub">{r.reason}</div>}<EvidenceLinks projectId={ws.projectId} r={r} /></> : "–"}</td>
                  <td><RerunButton ws={ws} caseId={c.id} /></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Async>
    </Card>
  );
}
