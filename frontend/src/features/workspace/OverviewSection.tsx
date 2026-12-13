import { Link } from "react-router-dom";

import { RESULT_STATUSES, type ElementStatus } from "../../api/types";
import { workspaceApi } from "../../api/workspace";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { RunStateBadge } from "../runs/RunStateBadge";
import { ELEMENT, LEVEL, RESULT, RUN_KIND } from "../results/labels";
import { StatusPill, when } from "./bits";
import type { Ws } from "./WorkspacePage";

/** The app at a glance; every number opens the rows behind it. */
export function OverviewSection({ ws }: { ws: Ws }) {
  const ov = useAsync(() => workspaceApi.overview(ws.projectId, ws.appId), [ws.projectId, ws.appId, ws.refreshKey]);
  return (
    <Async {...ov} what="Loading overview">
      {(o) => {
        const cases = Object.values(o.cases).reduce((a, b) => a + (b ?? 0), 0);
        const tiles = [
          { n: o.screens, label: "Screens", to: ws.path("explorer") },
          { n: o.elements, label: "Elements", to: ws.path("elements") },
          { n: o.features.length, label: "Features", to: ws.path("map") },
          { n: o.journeys, label: "Journeys", to: ws.path("journeys") },
          { n: cases, label: "Test cases", to: ws.path("cases") },
          { n: o.actions, label: "Actions", to: ws.path("actions") },
        ];
        return (
          <>
            <Card title="What we know" subtitle={o.model ? `From exploration v${o.model.version}, ${when(o.model.created_at)}.` : "Not explored yet."}>
              <div className="tiles">
                {tiles.map((t) => <Link key={t.label} className="score-tile" to={t.to}><div className="score-n">{t.n}</div><div className="score-l">{t.label}</div></Link>)}
              </div>
            </Card>

            <Card title="Latest results" subtitle="Each test's most recent result.">
              <div className="score">
                {RESULT_STATUSES.map((s) => (
                  <Link key={s} className={`score-tile ${RESULT[s].tone}`} to={ws.path("cases")} title={RESULT[s].hint}>
                    <div className="score-n">{o.results[s] ?? 0}</div><div className="score-l">{RESULT[s].label}</div>
                  </Link>
                ))}
              </div>
            </Card>

            <Card title="Elements by status">
              {o.elements === 0 ? <Empty>No elements found yet.</Empty> : (
                <div className="chips">
                  {(Object.keys(ELEMENT) as ElementStatus[]).filter((s) => o.elements_by_status[s]).map((s) => (
                    <Link key={s} className="chip" to={ws.path("elements", `?status=${s}`)}>{ELEMENT[s].label} {o.elements_by_status[s]}</Link>
                  ))}
                </div>
              )}
            </Card>

            {o.by_level.length > 0 && (
              <Card title="Progress per level">
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>Level</th><th>Tests</th><th>Tested</th><th>Passed</th><th>Failed</th></tr></thead>
                    <tbody>{o.by_level.map((l) => (
                      <tr key={l.level}><td><b>Level {l.level}</b><div className="sub">{LEVEL[l.level] ?? ""}</div></td>
                        <td>{l.cases}</td><td>{l.tested}</td><td>{l.passed}</td><td>{l.failed}</td></tr>
                    ))}</tbody>
                  </table>
                </div>
              </Card>
            )}

            <Card title="Latest run">
              {o.last_run ? (
                <div className="row">
                  <Link to={ws.path("runs", `?run=${o.last_run.id}`)}><b>{RUN_KIND[o.last_run.kind] ?? o.last_run.kind}</b> · run {o.last_run.id}</Link>
                  <RunStateBadge state={o.last_run.state} />
                  <span className="small muted">{when(o.last_run.created_at)}</span>
                </div>
              ) : <Empty>Nothing has run yet.</Empty>}
            </Card>

            <Card title="Recent AI decisions" subtitle="What the AI (or you) chose to press, and why.">
              {o.recent_ai.length === 0 ? <Empty>No AI decisions yet.</Empty> : (
                <ul className="steps-list">
                  {o.recent_ai.map((d) => (
                    <li key={d.id} className="row">
                      <Link to={ws.path("actions", `?open=${d.id}`)}><b>{d.kind}</b> {d.element ?? ""}</Link>
                      <span className="small muted" style={{ flex: 1 }}>{d.reason}</span>
                      <StatusPill status={d.status} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        );
      }}
    </Async>
  );
}
