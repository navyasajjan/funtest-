import type { ResultStatus, Severity } from "../../api/types";
import { Pill } from "../../components/ui/Pill";
import { RESULT } from "./labels";

export function ResultBadge({ status, severity }: { status: ResultStatus; severity?: Severity | null }) {
  const r = RESULT[status];
  return <Pill tone={r.tone} title={r.hint}>{r.label}{severity ? ` · ${severity}` : ""}</Pill>;
}
