import { Card } from "../../components/ui/Card";
import { PRESETS } from "./presets";
import type { Ws } from "./WorkspacePage";

/** One click to test again just the part you care about. */
export function QuickRetest({ ws }: { ws: Ws }) {
  const off = !ws.env || ws.running || ws.starting;
  return (
    <Card title="Quick retest" subtitle={ws.running ? "A run is going now; these come back when it ends." : "Each button starts a run and shows it live."}>
      <div className="presets">
        {PRESETS.map((p) => (
          <button key={p.key} className="menu-item preset" disabled={off} onClick={() => ws.start(p)}>
            {p.label}<small>{p.hint}</small>
          </button>
        ))}
      </div>
    </Card>
  );
}
