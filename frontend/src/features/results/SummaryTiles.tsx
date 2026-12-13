import { RESULT_STATUSES, type ResultStatus } from "../../api/types";
import { RESULT } from "./labels";

/** Four big numbers and one bar: the whole run at a glance. */
export function SummaryTiles({ counts }: { counts: Partial<Record<ResultStatus, number>> }) {
  const total = RESULT_STATUSES.reduce((n, s) => n + (counts[s] ?? 0), 0);
  return (
    <div className="stack">
      <div className="score" role="list" aria-label="Results">
        {RESULT_STATUSES.map((s) => (
          <div key={s} className={`score-tile ${RESULT[s].tone}`} role="listitem" title={RESULT[s].hint}>
            <div className="score-n">{counts[s] ?? 0}</div>
            <div className="score-l">{RESULT[s].label}</div>
          </div>
        ))}
      </div>
      {total > 0 && (
        <div className="bar" aria-hidden="true">
          {RESULT_STATUSES.map((s) => <span key={s} className={RESULT[s].tone} style={{ width: `${(100 * (counts[s] ?? 0)) / total}%` }} />)}
        </div>
      )}
    </div>
  );
}
