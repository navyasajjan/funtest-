import { useMemo, useState } from "react";

import { appsApi } from "../../api/apps";
import type { CaseStatus, TestCase } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Async, Empty, ErrorBox } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { CASE, KIND, LEVEL } from "../results/labels";
import { ResultBadge } from "../results/ResultBadge";
import { CaseEditor } from "./CaseEditor";

type View = "in_use" | "needs_look" | "off";
const VIEWS: { key: View; label: string; statuses: CaseStatus[] }[] = [
  { key: "in_use", label: "In use", statuses: ["new", "active", "changed", "quarantined"] },
  { key: "needs_look", label: "Worth a look", statuses: ["new", "changed", "quarantined"] },
  { key: "off", label: "Off or retired", statuses: ["disabled", "obsolete"] },
];

interface Props {
  projectId: number; appId: number; appName: string; startUrl: string; refreshKey: unknown; isWeb?: boolean;
  busy?: boolean; canRun?: boolean; onTest?: (caseIds: number[]) => void; // step 2: run the tests a person picked
}

const RUNNABLE: CaseStatus[] = ["new", "active", "changed", "quarantined"];

export function CasesCard({ projectId, appId, appName, startUrl, refreshKey, isWeb = true, busy = false, canRun = false, onTest }: Props) {
  const cases = useAsync(() => appsApi.cases(projectId, appId), [projectId, appId, refreshKey]);
  const [view, setView] = useState<View>("in_use");
  const [editing, setEditing] = useState<TestCase | "new" | null>(null);
  const [actionErr, setActionErr] = useState<unknown>(null);
  const [level, setLevel] = useState<number | "all">("all");
  const [picked, setPicked] = useState<Set<number>>(new Set());

  const counts = useMemo(() => Object.fromEntries(VIEWS.map((v) => [v.key, (cases.data ?? []).filter((c) => v.statuses.includes(c.status)).length])), [cases.data]);
  const shown = useMemo(() => {
    const statuses = VIEWS.find((v) => v.key === view)!.statuses;
    return (cases.data ?? []).filter((c) => statuses.includes(c.status) && (level === "all" || c.level === level));
  }, [cases.data, view, level]);
  const levelsHere = useMemo(() => [...new Set((cases.data ?? []).map((c) => c.level))].sort(), [cases.data]);
  const pickable = shown.filter((c) => RUNNABLE.includes(c.status) && !c.blocked_reason);
  const pickedHere = (cases.data ?? []).filter((c) => picked.has(c.id) && RUNNABLE.includes(c.status));
  const allShownPicked = pickable.length > 0 && pickable.every((c) => picked.has(c.id));

  function toggle(ids: number[], on: boolean) {
    setPicked((cur) => { const next = new Set(cur); ids.forEach((id) => (on ? next.add(id) : next.delete(id))); return next; });
  }

  async function setCaseStatus(c: TestCase, to: "active" | "disabled") {
    setActionErr(null);
    try { await appsApi.updateCase(projectId, appId, c.id, { status: to }); cases.reload(); } catch (e) { setActionErr(e); }
  }

  return (
    <Card title={`Tests for ${appName}`} subtitle="Written from what exploring found, and kept up to date as the site changes."
          actions={
            <div className="row">
              {onTest && (
                <Button variant="primary" disabled={busy || !canRun || pickedHere.length === 0}
                        title={canRun ? "Run only the tests you ticked" : "Record the site owner's permission first"}
                        onClick={() => { onTest(pickedHere.map((c) => c.id)); setPicked(new Set()); }}>
                  Test selected{pickedHere.length ? ` (${pickedHere.length})` : ""}
                </Button>
              )}
              <Button onClick={() => setEditing("new")}>Write a test</Button>
            </div>
          }>
      <div className="stack">
        {editing && (
          <CaseEditor projectId={projectId} appId={appId} startUrl={startUrl} existing={editing === "new" ? undefined : editing}
                      onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); cases.reload(); }} />
        )}
        {actionErr != null && <ErrorBox error={actionErr} />}
        <Async {...cases} what="Loading tests" isEmpty={(d: TestCase[]) => d.length === 0}
               empty={<Empty title="No tests yet">Choose <b>Explore</b> on the Overview tab: tests are written from what it finds. Then tick the ones to run here.</Empty>}>
          {() => (
            <>
              <div className="chips" role="group" aria-label="Show">
                {VIEWS.map((v) => <button key={v.key} className="chip" aria-pressed={v.key === view} onClick={() => setView(v.key)}>{v.label} {counts[v.key]}</button>)}
              </div>
              {levelsHere.length > 1 && (
                <div className="chips" role="group" aria-label="Level">
                  <button className="chip" aria-pressed={level === "all"} onClick={() => setLevel("all")}>All levels</button>
                  {levelsHere.map((n) => <button key={n} className="chip" aria-pressed={level === n} onClick={() => setLevel(n)} title={LEVEL[n]}>Level {n}</button>)}
                </div>
              )}
              {shown.length === 0 ? <Empty>Nothing here.</Empty> : (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr>
                      {onTest && <th><input type="checkbox" aria-label="Pick every test shown" checked={allShownPicked} disabled={!pickable.length}
                                            onChange={(e) => toggle(pickable.map((c) => c.id), e.target.checked)} /></th>}
                      <th>Test</th><th>State</th><th>Last result</th><th><span className="sr-only">Actions</span></th>
                    </tr></thead>
                    <tbody>
                      {shown.map((c) => (
                        <tr key={c.id}>
                          {onTest && <td><input type="checkbox" aria-label={`Pick “${c.title}”`} checked={picked.has(c.id)}
                                                disabled={!RUNNABLE.includes(c.status) || !!c.blocked_reason}
                                                onChange={(e) => toggle([c.id], e.target.checked)} /></td>}
                          <td>
                            {c.title}
                            <div className="sub">
                              Level {c.level} · {KIND[c.kind] ?? c.kind}{c.suites.includes("smoke") ? " · in quick check" : ""}{c.source === "user" ? " · yours" : c.source === "ai" ? " · suggested by AI" : ""}
                              {c.blocked_reason && ` · never pressed (${c.blocked_reason})`}
                            </div>
                          </td>
                          <td><Pill tone={CASE[c.status].tone} title={CASE[c.status].hint}>{CASE[c.status].label}</Pill></td>
                          <td>{c.last_status ? <ResultBadge status={c.last_status} /> : <span className="muted small">Not run yet</span>}</td>
                          <td>
                            <div className="row-actions">
                              <Button variant="ghost" className="btn-sm" onClick={() => setEditing(c)}>Edit</Button>
                              {isWeb && <a className="btn btn-ghost btn-sm" href={`/api/projects/${projectId}/apps/${appId}/cases/${c.id}/export`}
                                           title="Download as a stand-alone Playwright test (pytest)">Download</a>}
                              {c.status === "quarantined" && <Button variant="ghost" className="btn-sm" onClick={() => setCaseStatus(c, "active")}>Trust again</Button>}
                              {c.status === "disabled" && <Button variant="ghost" className="btn-sm" onClick={() => setCaseStatus(c, "active")}>Turn on</Button>}
                              {!["disabled", "obsolete", "quarantined"].includes(c.status) && <Button variant="ghost" className="btn-sm" onClick={() => setCaseStatus(c, "disabled")}>Turn off</Button>}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </Async>
      </div>
    </Card>
  );
}
