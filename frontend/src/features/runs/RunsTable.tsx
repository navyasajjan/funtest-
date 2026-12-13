import type { Run } from "../../api/types";
import { levelsLabel, RUN_KIND } from "../results/labels";
import { RunStateBadge } from "./RunStateBadge";

interface Props {
  runs: Run[];
  selected: number | null;
  onSelect: (id: number) => void;
}

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

function took(r: Run): string {
  if (!r.claimed_at || !r.ended_at) return "";
  const s = Math.round((Date.parse(r.ended_at) - Date.parse(r.claimed_at)) / 1000);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

export function RunsTable({ runs, selected, onSelect }: Props) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead><tr><th>Run</th><th>Status</th><th>Started</th><th>Took</th></tr></thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} className={r.id === selected ? "selected" : undefined}>
              <td>
                <button className="linklike" onClick={() => onSelect(r.id)}><b>{RUN_KIND[r.kind] ?? r.kind}</b></button>
                <div className="sub">Run {r.id}{r.kind === "levels" ? ` · ${levelsLabel(r.params?.levels)}` : ""}{r.params?.suite === "smoke" ? " · quick check" : r.params?.suite === "failed" ? " · re-test failures" : ""}</div>
              </td>
              <td><RunStateBadge state={r.state} /></td>
              <td className="small muted">{when(r.created_at)}</td>
              <td className="small muted">{took(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
