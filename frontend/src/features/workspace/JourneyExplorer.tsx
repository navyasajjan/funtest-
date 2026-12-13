import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useNavigate } from "react-router-dom";

import type { Journeys } from "../../api/types";
import { workspaceApi } from "../../api/workspace";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { ActionPictures, StatusPill } from "./bits";
import { layoutJourney, NODE_H, NODE_W } from "./geometry";
import type { Ws } from "./WorkspacePage";

type View = { x: number; y: number; w: number; h: number };
const PAD = 40;
const onEnter = (fn: () => void) => (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } };

/** Screens as boxes, presses as arrows, in columns by level. Drag to move, wheel or buttons to zoom. */
export function JourneyExplorer({ ws }: { ws: Ws }) {
  const j = useAsync(() => workspaceApi.journeys(ws.projectId, ws.appId), [ws.projectId, ws.appId, ws.refreshKey]);
  const [actionId, setActionId] = useState<number | null>(null);
  return (
    <>
      <Async {...j} what="Loading journeys" isEmpty={(d) => d.nodes.length === 0}
             empty={<Card><Empty title="No journeys yet">Explore the app first: each screen and how to reach it shows up here.</Empty></Card>}>
        {(d) => <Graph key={d.nodes.length} ws={ws} data={d} onAction={setActionId} />}
      </Async>
      {actionId != null && <ActionPanel key={actionId} ws={ws} id={actionId} />}
    </>
  );
}

function Graph({ ws, data, onAction }: { ws: Ws; data: Journeys; onAction: (id: number) => void }) {
  const navigate = useNavigate();
  const { pos, width, height } = layoutJourney(data.nodes, data.edges, data.start);
  const full: View = { x: -PAD, y: -PAD, w: width + 2 * PAD, h: height + 2 * PAD };
  const [view, setView] = useState<View>(full);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; v: View } | null>(null);
  const byFp = new Map(data.nodes.map((n) => [n.fingerprint, n]));

  const zoom = (f: number) => setView((v) => ({ x: v.x + (v.w * (1 - f)) / 2, y: v.y + (v.h * (1 - f)) / 2, w: v.w * f, h: v.h * f }));
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15); };
    el.addEventListener("wheel", wheel, { passive: false }); // React's wheel listener is passive, so it cannot stop the page scrolling
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  function down(e: PointerEvent<SVGSVGElement>) {
    if ((e.target as Element).closest("[role=button]")) return;
    drag.current = { x: e.clientX, y: e.clientY, v: view };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function move(e: PointerEvent<SVGSVGElement>) {
    const d = drag.current;
    if (!d) return;
    const scale = d.v.w / e.currentTarget.clientWidth;
    setView({ ...d.v, x: d.v.x - (e.clientX - d.x) * scale, y: d.v.y - (e.clientY - d.y) * scale });
  }

  return (
    <Card title="Journeys" subtitle={`${data.nodes.length} screens, ${data.edges.length} links. Pick a screen to open it, or an arrow to see that press.`}
          actions={<>
            <Button className="btn-sm" variant="ghost" onClick={() => zoom(1 / 1.25)} aria-label="Zoom in">+</Button>
            <Button className="btn-sm" variant="ghost" onClick={() => zoom(1.25)} aria-label="Zoom out">−</Button>
            <Button className="btn-sm" variant="ghost" onClick={() => setView(full)}>Fit</Button></>}>
      <svg ref={svg} className="journey" viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} role="group" aria-label="Journey graph"
           onPointerDown={down} onPointerMove={move} onPointerUp={() => { drag.current = null; }}>
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" className="journey-arrow" />
          </marker>
        </defs>
        {data.edges.map((e, i) => {
          const a = pos.get(e.from_fp), b = pos.get(e.to_fp);
          if (!a || !b || e.from_fp === e.to_fp) return null;
          const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2, x2 = b.x, y2 = b.y + NODE_H / 2;
          const bend = Math.max(40, Math.abs(x2 - x1) / 2);
          const d = `M${x1} ${y1} C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`;
          const id = e.last_action_id;
          const label = `${byFp.get(e.from_fp)?.title || e.from_fp} → ${byFp.get(e.to_fp)?.title || e.to_fp} by ${e.element}`;
          return (
            <g key={i} className={`journey-edge${id ? " clickable" : ""}`} {...(id ? { role: "button", tabIndex: 0, "aria-label": `Show press: ${label}`,
                onClick: () => onAction(id), onKeyDown: onEnter(() => onAction(id)) } : {})}>
              <title>{label}</title>
              <path d={d} className="journey-hit" />
              <path d={d} className="journey-line" markerEnd="url(#arrow)" />
              <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 4} textAnchor="middle" className="journey-label">{e.element.slice(0, 24)}</text>
            </g>
          );
        })}
        {data.nodes.map((n) => {
          const p = pos.get(n.fingerprint)!;
          const open = () => navigate(ws.path("explorer", `?screen=${n.id}`));
          return (
            <g key={n.id} className={`journey-node${n.fingerprint === data.start ? " start" : ""}`} transform={`translate(${p.x} ${p.y})`}
               role="button" tabIndex={0} aria-label={`Open screen ${n.title || n.template}`} onClick={open} onKeyDown={onEnter(open)}>
              <rect width={NODE_W} height={NODE_H} rx={10} />
              <text x={10} y={21} className="journey-title">{(n.title || n.template).slice(0, 22)}</text>
              <text x={10} y={40} className="journey-sub">{n.level != null ? `Level ${n.level} · ` : ""}{n.feature.slice(0, 16)}</text>
            </g>
          );
        })}
      </svg>
    </Card>
  );
}

function ActionPanel({ ws, id }: { ws: Ws; id: number }) {
  const a = useAsync(() => workspaceApi.action(ws.projectId, ws.appId, id), [ws.projectId, ws.appId, id]);
  return (
    <Async {...a} what="Loading the press">
      {(row) => row ? (
        <Card title={`${row.kind} ${row.element?.name ?? ""}`} subtitle={row.reason} actions={<StatusPill status={row.status} />}>
          <ActionPictures ws={ws} a={row} />
        </Card>
      ) : <Card><Empty>That press is no longer recorded.</Empty></Card>}
    </Async>
  );
}
