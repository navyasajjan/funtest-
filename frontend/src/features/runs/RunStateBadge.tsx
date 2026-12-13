import type { RunState } from "../../api/types";
import { Pill } from "../../components/ui/Pill";
import { RUN } from "../results/labels";

export function RunStateBadge({ state }: { state: RunState }) {
  const r = RUN[state];
  return <Pill tone={r.tone} live={r.live}>{r.label}</Pill>;
}
