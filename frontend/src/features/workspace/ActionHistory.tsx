import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import type { ActionRow, ElementStatus } from "../../api/types";
import { workspaceApi } from "../../api/workspace";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Async, Empty, ErrorBox } from "../../components/ui/StateViews";
import { useAsync } from "../../hooks/useAsync";
import { ELEMENT } from "../results/labels";
import { ActionPictures, Json, RerunButton, StatusPill, when } from "./bits";
import type { Ws } from "./WorkspacePage";

const PHASES = { "": "All", discover: "Exploring", test: "Testing", explore: "AI exploring", replay: "Replay" } as const;
const BY = { test: "the test", rule: "a rule", ai: "the AI", person: "you", replay: "a replay" } as const;
const PAGE = 50;

/** Every action, newest first. ?open=<id> starts at that action, opened. */
export function ActionHistory({ ws }: { ws: Ws }) {
  const [params, setParams] = useSearchParams();
  const phase = params.get("phase") ?? "", status = params.get("status") ?? "", q = params.get("q") ?? "";
  const runId = Number(params.get("run")) || undefined, openId = Number(params.get("open")) || undefined;
  const [text, setText] = useState(q);
  const [open, setOpen] = useState<number | null>(openId ?? null);
  const filter = { phase, status, q, run_id: runId, limit: PAGE };
  const first = useAsync(() => workspaceApi.actions(ws.projectId, ws.appId, { ...filter, before_id: openId ? openId + 1 : undefined }),
    [ws.projectId, ws.appId, phase, status, q, runId, openId, ws.refreshKey]);
  const [older, setOlder] = useState<{ key: unknown; rows: ActionRow[]; done: boolean }>({ key: null, rows: [], done: false });
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const extra = older.key === first.data ? older : { key: first.data, rows: [], done: false }; // new filters drop older pages

  const set = (k: string, v: string) => { const n = new URLSearchParams(params); n.delete("open"); if (v) n.set(k, v); else n.delete(k); setParams(n); };
  async function more(all: ActionRow[]) {
    setLoading(true);
    setErr(null);
    try {
      const rows = await workspaceApi.actions(ws.projectId, ws.appId, { ...filter, before_id: all[all.length - 1].id });
      setOlder({ key: first.data, rows: [...extra.rows, ...rows], done: rows.length < PAGE });
    } catch (e) { setErr(e); } finally { setLoading(false); }
  }

  return (
    <Card title="Action history" subtitle={`Every press, newest first${runId ? `, run ${runId}` : ""}${openId ? `, from action ${openId}` : ""}.`}>
      <div className="stack">
        <div className="chips" role="group" aria-label="When">
          {Object.entries(PHASES).map(([k, label]) => <button key={k} className="chip" aria-pressed={phase === k} onClick={() => set("phase", k)}>{label}</button>)}
        </div>
        <form className="row" role="search" onSubmit={(e: FormEvent) => { e.preventDefault(); set("q", text.trim()); }}>
          <select className="input" aria-label="Status" value={status} onChange={(e) => set("status", e.target.value)}>
            <option value="">Any result</option>
            {(Object.keys(ELEMENT) as ElementStatus[]).map((s) => <option key={s} value={s}>{ELEMENT[s].label}</option>)}
          </select>
          <input className="input" style={{ flex: 1 }} aria-label="Element or reason" placeholder="Element or reason contains…" value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn" type="submit">Search</button>
        </form>
        <Async {...first} what="Loading actions" isEmpty={(d) => d.length === 0} empty={<Empty>No actions match.</Empty>}>
          {(rows) => {
            const all = [...rows, ...extra.rows];
            return (
              <>
                <ol className="timeline">
                  {all.map((a) => (
                    <li key={a.id}>
                      <div className="row">
                        <button className="linklike" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>
                          <b>{a.kind}</b> {a.element?.name ?? a.url ?? ""}
                        </button>
                        <StatusPill status={a.status} />
                        <span className="small muted" style={{ flex: 1 }}>
                          {when(a.at)} · {PHASES[a.phase] ?? a.phase} · chosen by {BY[a.chosen_by] ?? a.chosen_by}{a.case_title ? ` · ${a.case_title}` : ""}
                        </span>
                        <RerunButton ws={ws} caseId={a.case_id} />
                      </div>
                      {a.reason && <div className="small muted">{a.reason}</div>}
                      {open === a.id && (
                        <div className="stack" style={{ marginTop: ".6rem" }}>
                          <ActionPictures ws={ws} a={a} />
                          <div className="small muted">{a.connector === "adb" ? "Android" : "Browser"} · {a.from_screen ?? "?"} → {a.to_screen ?? "?"}
                            {a.duration_ms != null && ` · ${a.duration_ms} ms`}{a.run_id && ` · run ${a.run_id}`}</div>
                          {a.element?.locator != null && <details className="disclosure"><summary>How it is found</summary><Json value={a.element.locator} /></details>}
                        </div>
                      )}
                    </li>
                  ))}
                </ol>
                {err != null && <ErrorBox error={err} />}
                {!extra.done && rows.length === PAGE && <Button busy={loading} onClick={() => more(all)}>Show older</Button>}
              </>
            );
          }}
        </Async>
      </div>
    </Card>
  );
}
