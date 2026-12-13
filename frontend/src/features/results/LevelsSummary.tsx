import type { ResultStatus, RunLevel } from "../../api/types";
import { Pill } from "../../components/ui/Pill";
import { LEVEL_STATE } from "./labels";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleTimeString(undefined, { timeStyle: "short" }) : "–");
const n = (c: Partial<Record<ResultStatus, number>> | undefined, s: ResultStatus) => c?.[s] ?? 0;

/** A level run's record per level: when it ran, what it found, what it skipped as duplicates, and its results,
 *  split into navigation (pages, links, tabs) and functional checks (buttons, cards, search). */
export function LevelsSummary({ levels }: { levels: RunLevel[] }) {
  return (
    <div className="stack">
      <div className="table-wrap">
        <table className="table">
          <thead><tr>
            <th>Level</th><th>Status</th><th>Found</th><th>Navigation</th><th>Functional</th>
            <th title="Passed / failed / blocked / inconclusive">Results</th><th>Skipped</th><th>Not tested</th>
          </tr></thead>
          <tbody>
            {levels.map((l) => {
              const st = LEVEL_STATE[l.state];
              const all = l.results.all;
              const tested = (["PASS", "FAIL", "BLOCKED", "INCONCLUSIVE"] as ResultStatus[]).reduce((a, s) => a + n(all, s), 0);
              const nav = l.results.navigation, fn = l.results.functional;
              return (
                <tr key={l.level}>
                  <td><b>Level {l.level}</b><div className="sub">{l.name}</div></td>
                  <td><Pill tone={st.tone}>{st.label}</Pill><div className="sub">{when(l.started_at)} → {when(l.ended_at)}</div></td>
                  <td>{l.stats.screens_found ?? 0} screens<div className="sub">{Object.values(l.stats.elements ?? {}).reduce((a, b) => a + b, 0)} controls</div></td>
                  <td>{n(nav, "PASS")} of {Object.values(nav).reduce((a, b) => a + (b ?? 0), 0)} worked</td>
                  <td>{n(fn, "PASS")} of {Object.values(fn).reduce((a, b) => a + (b ?? 0), 0)} worked</td>
                  <td className="small">
                    {n(all, "PASS")} passed · {n(all, "FAIL")} failed · {n(all, "BLOCKED")} blocked · {n(all, "INCONCLUSIVE")} unclear
                    <div className="sub">{tested} of {l.stats.tests ?? 0} tests done</div>
                  </td>
                  <td>{l.stats.skipped_duplicates ?? 0}<div className="sub">duplicates</div></td>
                  <td>{(l.stats.untested ?? 0) + (l.stats.not_runnable ?? 0)}
                    <div className="sub">{l.stats.not_runnable ? `${l.stats.not_runnable} switched off or retired` : ""}</div></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {levels.some((l) => l.stats.duplicates?.length) && (
        <details className="disclosure">
          <summary>What was skipped as a duplicate, and why</summary>
          {levels.filter((l) => l.stats.duplicates?.length).map((l) => (
            <div key={l.level} className="stack" style={{ gap: ".25rem", marginTop: ".5rem" }}>
              <b className="small">Level {l.level}{(l.stats.skipped_duplicates ?? 0) > l.stats.duplicates!.length ? ` (first ${l.stats.duplicates!.length} of ${l.stats.skipped_duplicates})` : ""}</b>
              <ul className="small" style={{ margin: 0 }}>
                {l.stats.duplicates!.map((d, i) => <li key={i}>{d.what}: <span className="muted">{d.why} (same as {d.same_as})</span></li>)}
              </ul>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
