import { useMemo, useState } from "react";

import { resultsApi } from "../../api/results";
import { RESULT_STATUSES, type Result, type ResultStatus } from "../../api/types";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { KIND, LEVEL, RESULT } from "./labels";
import { LevelsSummary } from "./LevelsSummary";
import { ResultBadge } from "./ResultBadge";
import { Pill } from "../../components/ui/Pill";

const CHANGE = { new_failure: { tone: "fail", label: "New failure" }, fixed: { tone: "pass", label: "Fixed" }, still_failing: { tone: "idle", label: "Still failing" } } as const;

const EVIDENCE: Record<string, string> = { screenshot: "Step", video: "Video", trace: "Trace", console: "Page log", network: "Network" };

export function EvidenceLinks({ projectId, r }: { projectId: number; r: Result }) {
  if (!r.evidence.length) return null;
  return (
    <div className="row small" style={{ marginTop: ".35rem" }}>
      {r.evidence.map((e) => (
        <a key={e.id} href={resultsApi.evidenceUrl(projectId, e.id)} target="_blank" rel="noreferrer">
          {EVIDENCE[e.type] ?? e.type}{e.step_n != null ? ` ${e.step_n}` : ""}
        </a>
      ))}
    </div>
  );
}

/** A finished run's results: the score, then each test with what happened and its evidence. Problems first. */
export function ResultsPanel({ projectId, runId, refreshKey }: { projectId: number; runId: number; refreshKey: unknown }) {
  const res = useAsync(() => resultsApi.forRun(projectId, runId), [projectId, runId, refreshKey]);
  const lv = useAsync(() => resultsApi.levels(projectId, runId), [projectId, runId, refreshKey]);
  // open on what needs a person's attention; passes are one click away
  const [only, setOnly] = useState<ResultStatus | "all" | "attention">("attention");
  const [level, setLevel] = useState<number | "all">("all"); // a level run: look at one level's results at a time
  const levels = lv.data ?? [];
  const inLevel = useMemo(() => (res.data?.results ?? []).filter((r) => level === "all" || r.level === level), [res.data, level]);
  const attention = useMemo(() => inLevel.filter((r) => r.status !== "PASS"), [inLevel]);
  const view = only === "attention" && attention.length === 0 ? "all" : only;
  const rows = useMemo(() => view === "attention" ? attention
    : inLevel.filter((r) => view === "all" || r.status === view), [inLevel, attention, view]);

  return (
    <Card title="Results" subtitle={attention.length ? `${attention.length} need your attention.` : "Everything passed."}
          actions={<a className="btn" href={resultsApi.reportUrl(projectId, runId)} target="_blank" rel="noreferrer">Open full report</a>}>
      <Async {...res} what="Loading results" isEmpty={(d) => d.results.length === 0}
             empty={<Empty title="No results yet">Results appear here as each test finishes.</Empty>}>
        {() => (
          <div className="stack">
            {levels.length > 0 && <LevelsSummary levels={levels} />}
            {levels.length > 1 && (
              <div className="chips" role="group" aria-label="Level">
                <button className="chip" aria-pressed={level === "all"} onClick={() => setLevel("all")}>All levels</button>
                {levels.map((l) => (
                  <button key={l.level} className="chip" aria-pressed={level === l.level} onClick={() => setLevel(l.level)}>Level {l.level}</button>
                ))}
              </div>
            )}
            <div className="chips" role="group" aria-label="Show">
              {attention.length > 0 && (
                <button className="chip" aria-pressed={view === "attention"} onClick={() => setOnly("attention")}>Needs attention {attention.length}</button>
              )}
              <button className="chip" aria-pressed={view === "all"} onClick={() => setOnly("all")}>All {inLevel.length}</button>
              {RESULT_STATUSES.map((s) => [s, inLevel.filter((r) => r.status === s).length] as const).filter(([, c]) => c > 0).map(([s, c]) => (
                <button key={s} className="chip" aria-pressed={view === s} onClick={() => setOnly(s)}>{RESULT[s].label} {c}</button>
              ))}
            </div>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Test</th><th>Result</th><th>What happened</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td><b>{r.title}</b><div className="sub">{KIND[r.kind] ?? r.kind}{levels.length > 0 && r.level ? ` · Level ${r.level} (${LEVEL[r.level]})` : ""}</div></td>
                      <td><div className="stack" style={{ gap: ".3rem", justifyItems: "start" }}>
                        <ResultBadge status={r.status} severity={r.status === "FAIL" ? r.severity : null} />
                        {r.change && r.change in CHANGE && <Pill tone={CHANGE[r.change as keyof typeof CHANGE].tone}>{CHANGE[r.change as keyof typeof CHANGE].label}</Pill>}
                      </div></td>
                      <td>{r.actual}{r.reason && <div className="sub">{r.reason}</div>}<EvidenceLinks projectId={projectId} r={r} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Async>
    </Card>
  );
}
