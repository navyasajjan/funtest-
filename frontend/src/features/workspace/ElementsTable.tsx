import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { ElementStatus } from "../../api/types";
import { workspaceApi } from "../../api/workspace";
import { Card } from "../../components/ui/Card";
import { Async, Empty } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { ELEMENT, KIND } from "../results/labels";
import { StatusPill, when } from "./bits";
import type { Ws } from "./WorkspacePage";

/** Every element of the latest exploration; filter by status, kind and name. Filters live in the address. */
export function ElementsTable({ ws }: { ws: Ws }) {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "", kind = params.get("kind") ?? "", q = params.get("q") ?? "";
  const [text, setText] = useState(q);
  const rows = useAsync(() => workspaceApi.elements(ws.projectId, ws.appId, { status, kind, q }), [ws.projectId, ws.appId, status, kind, q, ws.refreshKey]);
  const set = (k: string, v: string) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n); };
  const search = (e: FormEvent) => { e.preventDefault(); set("q", text.trim()); };

  return (
    <Card title="Screens and elements" subtitle="Everything found on every screen, and what pressing it proved.">
      <div className="stack">
        <div className="chips" role="group" aria-label="Status">
          <button className="chip" aria-pressed={!status} onClick={() => set("status", "")}>All</button>
          {(Object.keys(ELEMENT) as ElementStatus[]).map((s) => (
            <button key={s} className="chip" aria-pressed={status === s} onClick={() => set("status", s)} title={ELEMENT[s].hint}>{ELEMENT[s].label}</button>
          ))}
        </div>
        <form className="row" onSubmit={search} role="search">
          <select className="input" aria-label="Kind" value={kind} onChange={(e) => set("kind", e.target.value)}>
            <option value="">Any kind</option>
            {Object.entries(KIND).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            {kind && !(kind in KIND) && <option value={kind}>{kind}</option>}
          </select>
          <input className="input" style={{ flex: 1 }} aria-label="Name" placeholder="Name contains…" value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn" type="submit">Search</button>
        </form>
        <Async {...rows} what="Loading elements" isEmpty={(d) => d.length === 0} empty={<Empty>No elements match.</Empty>}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Element</th><th>Screen</th><th>Status</th><th>Actions</th></tr></thead>
                <tbody>{list.map((e) => (
                  <tr key={e.id}>
                    <td><b>{e.name || "Unnamed"}</b><div className="sub">{KIND[e.kind] ?? e.kind}</div></td>
                    <td><Link to={ws.path("explorer", `?screen=${e.screen_id}`)}>{e.screen_title || e.template}</Link>
                      {e.screen_level != null && <div className="sub">Level {e.screen_level}</div>}</td>
                    <td><StatusPill status={e.status} /></td>
                    <td>{e.actions}{e.last_action_id && <div className="sub"><Link to={ws.path("actions", `?open=${e.last_action_id}`)}>last {e.last_action_at ? when(e.last_action_at) : ""}</Link></div>}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Async>
      </div>
    </Card>
  );
}
