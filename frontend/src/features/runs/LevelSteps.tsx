import type { LevelPayload, ResultStatus } from "../../api/types";
import { Pill } from "../../components/ui/Pill";
import { LEVEL_STATE, RESULT } from "../results/labels";

const SHOWN: ResultStatus[] = ["PASS", "FAIL", "BLOCKED", "INCONCLUSIVE"];

/** A level run as it goes: each level asked for, which one is running, what it found and how its tests are doing. */
export function LevelSteps({ levels, counts }: { levels: Record<number, LevelPayload>; counts: Record<number, Partial<Record<ResultStatus, number>>> }) {
  const list = Object.values(levels).sort((a, b) => a.level - b.level);
  if (!list.length) return null;
  return (
    <ol className="level-steps" aria-label="Levels">
      {list.map((l) => {
        const c = counts[l.level] ?? l.stats.counts ?? {};
        const tested = SHOWN.reduce((n, s) => n + (c[s] ?? 0), 0);
        const st = LEVEL_STATE[l.state];
        return (
          <li key={l.level} className={`level-step ${l.state}`} aria-current={l.state === "running" ? "step" : undefined}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <b>Level {l.level} · {l.name}</b>
              <Pill tone={st.tone}>{st.label}</Pill>
            </div>
            {l.stats.tests != null && (
              <div className="small muted">
                {l.stats.screens_found ?? 0} screens · {Object.values(l.stats.elements ?? {}).reduce((a, b) => a + b, 0)} controls found ·
                {" "}{tested} of {l.stats.tests} tests done
                {(l.stats.skipped_duplicates ?? 0) > 0 && <> · {l.stats.skipped_duplicates} duplicates skipped</>}
                {(l.stats.untested ?? 0) > 0 && <> · {l.stats.untested} not tested</>}
              </div>
            )}
            {tested > 0 && (
              <div className="row small">
                {SHOWN.filter((s) => c[s]).map((s) => <span key={s} className={`count ${RESULT[s].tone}`}>{c[s]} {RESULT[s].label.toLowerCase()}</span>)}
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
