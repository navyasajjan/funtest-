import { useState } from "react";

import { workspaceApi } from "../../api/workspace";
import type { ActionRow, Box } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Pill } from "../../components/ui/Pill";
import { ELEMENT } from "../results/labels";
import { boxStyle } from "./geometry";
import { runCases } from "./presets";
import type { Ws } from "./WorkspacePage";

/** An element's or action's status as a word with its tone; unknown values show as they are. */
export function StatusPill({ status }: { status: string }) {
  const s = ELEMENT[status as keyof typeof ELEMENT];
  return s ? <Pill tone={s.tone} title={s.hint}>{s.label}</Pill> : <Pill tone="idle">{status}</Pill>;
}

export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export function Json({ value }: { value: unknown }) {
  return <pre className="log">{JSON.stringify(value, null, 2)}</pre>;
}

/** A picture with optional boxes drawn on it; boxes are in the picture's own pixels. */
export function Shot({ src, alt, boxes = [] }: { src: string; alt: string; boxes?: Box[] }) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  return (
    <div className="shot">
      <img src={src} alt={alt} onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
      {size && boxes.map((b, i) => <span key={i} className="box box-mark" style={boxStyle(b, size.w, size.h)} aria-hidden="true" />)}
    </div>
  );
}

/** Before and after pictures of one action, side by side; the pressed element is boxed on the before picture. */
export function ActionPictures({ ws, a }: { ws: Ws; a: ActionRow }) {
  const url = (w: "before" | "after") => workspaceApi.actionPictureUrl(ws.projectId, ws.appId, a.id, w);
  const what = `${a.kind} ${a.element?.name ?? ""}`.trim();
  return (
    <div className="pair">
      <figure>{a.has_before ? <Shot src={url("before")} alt={`Before: ${what}`} boxes={a.element?.bounds ? [a.element.bounds] : []} /> : <div className="empty small">No picture before</div>}
        <figcaption className="small muted">Before</figcaption></figure>
      <figure>{a.has_after ? <Shot src={url("after")} alt={`After: ${what}`} /> : <div className="empty small">No picture after</div>}
        <figcaption className="small muted">After</figcaption></figure>
    </div>
  );
}

export function RerunButton({ ws, caseId }: { ws: Ws; caseId: number | null }) {
  if (caseId == null) return null;
  return <Button className="btn-sm" disabled={!ws.env || ws.running} busy={ws.starting} onClick={() => ws.start(runCases([caseId]))}>Rerun this</Button>;
}
