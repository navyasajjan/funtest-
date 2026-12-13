import { appsApi } from "../../api/apps";
import type { TestCase } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { RESULT } from "../results/labels";
import type { Ws } from "./WorkspacePage";

const LEVELS = [1, 2, 3, 4];

/** Test cases grouped by suite, counted per level, with a Run button per suite. */
export function Suites({ ws }: { ws: Ws }) {
  const cases = useAsync(() => appsApi.cases(ws.projectId, ws.appId), [ws.projectId, ws.appId, ws.refreshKey]);
  return (
    <Card title="Test suites" subtitle="Each test can belong to several suites. Retired tests are left out.">
      <Async {...cases} what="Loading tests" isEmpty={(d) => d.length === 0} empty={<Empty>No tests yet. Explore the app first.</Empty>}>
        {(list) => {
          const suites = new Map<string, TestCase[]>();
          for (const c of list) if (c.status !== "obsolete") for (const s of c.suites) suites.set(s, [...(suites.get(s) ?? []), c]);
          if (!suites.size) return <Empty>No test belongs to a suite yet.</Empty>;
          return (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Suite</th>{LEVELS.map((l) => <th key={l}>Level {l}</th>)}<th>Last results</th><th /></tr></thead>
                <tbody>{[...suites.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([name, cs]) => (
                  <tr key={name}>
                    <td><b>{name}</b><div className="sub">{cs.length} tests</div></td>
                    {LEVELS.map((l) => <td key={l}>{cs.filter((c) => c.level === l).length || "–"}</td>)}
                    <td className="small">{(["PASS", "FAIL", "BLOCKED", "INCONCLUSIVE"] as const).map((s) => [s, cs.filter((c) => c.last_status === s).length] as const)
                      .filter(([, n]) => n).map(([s, n]) => `${n} ${RESULT[s].label.toLowerCase()}`).join(" · ") || "Not run yet"}</td>
                    <td><Button className="btn-sm" disabled={!ws.env || ws.running} busy={ws.starting}
                                onClick={() => ws.start({ key: `suite-${name}`, label: name, hint: "", kind: "execute", params: { suite: name } })}>Run</Button></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          );
        }}
      </Async>
    </Card>
  );
}
