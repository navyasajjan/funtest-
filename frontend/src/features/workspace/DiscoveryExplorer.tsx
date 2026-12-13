import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { discoveryApi } from "../../api/discovery";
import type { ActionRow, ElementRow, ScreenDetail, ScreenRow } from "../../api/types";
import { workspaceApi } from "../../api/workspace";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { ELEMENT } from "../results/labels";
import { ActionPictures, Json, RerunButton, StatusPill, when } from "./bits";
import { boxStyle, navTree } from "./geometry";
import type { Ws } from "./WorkspacePage";

/** Left: screens as a tree; middle: the screenshot with a box on every element; right: the chosen element and screen. */
export function DiscoveryExplorer({ ws }: { ws: Ws }) {
  const [params, setParams] = useSearchParams();
  const data = useAsync(() => Promise.all([workspaceApi.screens(ws.projectId, ws.appId), workspaceApi.journeys(ws.projectId, ws.appId)]),
    [ws.projectId, ws.appId, ws.refreshKey]);
  const screenId = Number(params.get("screen")) || data.data?.[0][0]?.id;
  const pick = (id: number) => setParams({ screen: String(id) });

  return (
    <Async {...data} what="Loading screens" isEmpty={([s]) => s.length === 0}
           empty={<Card><Empty title="Not explored yet">Run <b>Explore and test</b>: every screen it finds shows up here.</Empty></Card>}>
      {([screens, j]) => {
        const byFp = new Map(screens.map((s) => [s.fingerprint, s]));
        const tree = navTree(screens.map((s) => s.fingerprint), j.edges, j.start);
        const node = (fp: string): ReactNode => {
          const s = byFp.get(fp)!;
          const kids = tree.children.get(fp) ?? [];
          return (
            <li key={fp}>
              <button className="tree-item" aria-current={s.id === screenId || undefined} onClick={() => pick(s.id)}>
                {s.level != null && <span className="muted small">L{s.level} </span>}{s.title || s.template}
              </button>
              {kids.length > 0 && <ul>{kids.map(node)}</ul>}
            </li>
          );
        };
        return (
          <div className="explorer">
            <nav className="card tree" aria-label="Screens">
              <ul>{tree.roots.map(node)}</ul>
            </nav>
            {screenId ? <ScreenView key={screenId} ws={ws} id={screenId} row={screens.find((s) => s.id === screenId)} />
              : <Card><Empty>Pick a screen.</Empty></Card>}
          </div>
        );
      }}
    </Async>
  );
}

function ScreenView({ ws, id, row }: { ws: Ws; id: number; row: ScreenRow | undefined }) {
  const detail = useAsync(() => workspaceApi.screen(ws.projectId, ws.appId, id), [ws.projectId, ws.appId, id, ws.refreshKey]);
  const [selected, setSelected] = useState<number | null>(null);
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null);
  return (
    <Async {...detail} what="Loading screen">
      {(s) => {
        const el = s.elements.find((e) => e.id === selected);
        const boxed = s.elements.filter((e) => Array.isArray(e.data?.box));
        return (
          <>
            <Card title={s.title || s.template} subtitle={`${s.url} · ${s.elements.length} elements${row?.level != null ? ` · Level ${row.level}` : ""}`}>
              {s.has_screenshot ? (
                <div className="shot">
                  <img src={discoveryApi.screenshotUrl(ws.projectId, ws.appId, s.id)} alt={`Screen: ${s.title || s.template}`}
                       onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
                  {natural && boxed.map((e) => (
                    <button key={e.id} className={`box box-${ELEMENT[e.status]?.tone ?? "idle"}`} aria-pressed={e.id === selected}
                            style={boxStyle(e.data.box!, natural.w, natural.h)} onClick={() => setSelected(e.id)}
                            aria-label={`${e.name || e.kind}: ${ELEMENT[e.status]?.label ?? e.status}`} title={e.name} />
                  ))}
                </div>
              ) : <Empty>No picture of this screen.</Empty>}
              {s.elements.length > boxed.length && (
                <details className="disclosure">
                  <summary>{s.elements.length - boxed.length} elements without a position</summary>
                  <div className="chips">{s.elements.filter((e) => !boxed.includes(e)).map((e) => (
                    <button key={e.id} className="chip" aria-pressed={e.id === selected} onClick={() => setSelected(e.id)}>{e.name || e.kind}</button>
                  ))}</div>
                </details>
              )}
            </Card>
            <div className="stack">
              {el ? <ElementInfo el={el} /> : <Card><Empty>Pick a box to see the element.</Empty></Card>}
              <Card title="What the AI understood">
                {s.understanding ? <Json value={s.understanding} /> : <p className="muted small">Not read by the AI yet.</p>}
              </Card>
              <ScreenActions ws={ws} s={s} />
            </div>
          </>
        );
      }}
    </Async>
  );
}

function ElementInfo({ el }: { el: ElementRow }) {
  return (
    <Card title={el.name || "Unnamed element"} subtitle={el.kind} actions={<StatusPill status={el.status} />}>
      <div className="stack small">
        <div><b>How it is found</b><Json value={el.locator} /></div>
        <div><b>Properties</b><Json value={el.data} /></div>
        <div className="muted">{el.actions} actions{el.last_action_at ? `, last ${when(el.last_action_at)}` : ""}</div>
      </div>
    </Card>
  );
}

function ScreenActions({ ws, s }: { ws: Ws; s: ScreenDetail }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <Card title="Actions on this screen">
      {s.actions.length === 0 ? <Empty>Nothing pressed here yet.</Empty> : (
        <ul className="steps-list">
          {s.actions.slice(0, 30).map((a: ActionRow) => (
            <li key={a.id} className="stack" style={{ gap: ".4rem" }}>
              <div className="row">
                <button className="linklike" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>
                  <b>{a.kind}</b> {a.element?.name ?? ""}
                </button>
                <StatusPill status={a.status} />
                <RerunButton ws={ws} caseId={a.case_id} />
              </div>
              {open === a.id && <ActionPictures ws={ws} a={a} />}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
