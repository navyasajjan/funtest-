import { useSearchParams } from "react-router-dom";

import { Card } from "../../components/ui/Card";
import { Empty, Loading } from "../../components/ui/StateViews";
import { ResultsPanel } from "../results/ResultsPanel";
import { RunLive } from "../runs/RunLive";
import { RunsTable } from "../runs/RunsTable";
import type { Ws } from "./WorkspacePage";

const NO_RESULTS = ["discover", "ping", "login", "explore", "replay"];

/** This app's runs: the chosen one live (pause, resume, stop), its results, then the list. */
export function Execution({ ws, onRunEnded }: { ws: Ws; onRunEnded: () => void }) {
  const [params, setParams] = useSearchParams();
  const id = Number(params.get("run")) || ws.runs[0]?.id;
  const run = ws.runs.find((r) => r.id === id);
  if (!id) return <Card><Empty title="Nothing has run yet">Start one from <b>Quick retest</b> or <b>Test suites</b>.</Empty></Card>;
  return (
    <>
      {run ? (
        <>
          <RunLive key={run.id} projectId={ws.projectId} appId={ws.appId} runId={run.id} kind={run.kind} onChanged={onRunEnded} />
          {!NO_RESULTS.includes(run.kind) && run.state !== "queued" && (
            <ResultsPanel projectId={ws.projectId} runId={run.id} refreshKey={`${String(ws.refreshKey)}-${run.state}`} />
          )}
        </>
      ) : <Loading what="Loading the run" />}
      <Card title="Runs of this app" subtitle="Newest first.">
        <RunsTable runs={ws.runs} selected={id} onSelect={(r) => setParams({ run: String(r) })} />
      </Card>
    </>
  );
}
