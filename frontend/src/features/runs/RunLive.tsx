import { useEffect, useRef, useState } from "react";

import { runsApi } from "../../api/runs";
import { workspaceApi } from "../../api/workspace";
import { Pill } from "../../components/ui/Pill";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorBox, Loading } from "../../components/ui/StateViews";
import { ELEMENT, RUN_KIND } from "../results/labels";
import { SummaryTiles } from "../results/SummaryTiles";
import { HelpPrompt } from "./HelpPrompt";
import { LevelSteps } from "./LevelSteps";
import { OtpPrompt } from "./OtpPrompt";
import { RunStateBadge } from "./RunStateBadge";
import { useRunStream, type LiveRun } from "./useRunStream";

const CONNECTION = { connecting: "", live: "", reconnecting: "Reconnecting…", polling: "Live updates are slow right now", ended: "", refused: "" } as const;

/** One plain sentence for where the run is. */
function stage(live: LiveRun, kind: string): string {
  const tested = Object.values(live.counts).reduce((a, b) => a + (b ?? 0), 0);
  switch (live.state) {
    case "queued": return "Waiting to start…";
    case "waiting_otp": return live.help ? "Stuck: waiting for you to show the way" : "Waiting for your one-time code";
    case "running": {
      if (live.paused) return "Paused";
      const lvl = Object.values(live.levels).find((l) => l.state === "running");
      if (lvl) return `Level ${lvl.level} · ${lvl.name} · testing ${live.done} of ${live.total}`;
      if (kind === "levels") return "Exploring the levels you picked…";
      if (tested > 0 && live.total) return `Testing · ${live.done} of ${live.total}`;
      return kind === "login" ? "Logging in…" : kind === "execute" ? "Getting ready to test…" : "Exploring the site…";
    }
    case "done": return tested > 0 ? `Finished · ${tested} tests` : kind === "login" ? "Signed in. Tests will start signed in." : "Finished exploring";
    case "aborted": return "Stopped";
    case "error": return "The run didn't finish";
    default: return "";
  }
}

interface Props { projectId: number; runId: number; kind: string; onChanged: () => void; appId?: number } // appId: show the latest actions with pictures

export function RunLive({ projectId, runId, kind, onChanged, appId }: Props) {
  const live = useRunStream(projectId, runId);
  const [abortErr, setAbortErr] = useState<unknown>(null);
  const [aborting, setAborting] = useState<"abort" | "pause" | "resume" | null>(null);
  const logRef = useRef<HTMLPreElement>(null);
  const pct = live.total ? Math.round((100 * live.done) / live.total) : 0;
  const active = live.state === "queued" || live.state === "running" || live.state === "waiting_otp";
  const hasResults = Object.keys(live.counts).length > 0;

  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }); }, [live.lines.length]);
  // onChanged is a new function each render; only the end of the run matters
  useEffect(() => { if (live.mode === "ended") onChanged(); }, [live.mode]); // eslint-disable-line react-hooks/exhaustive-deps

  async function control(what: "abort" | "pause" | "resume") {
    setAborting(what);
    setAbortErr(null);
    try { await runsApi[what](projectId, runId); } catch (e) { setAbortErr(e); } finally { setAborting(null); }
  }

  if (live.mode === "refused") return <Card title="This run"><ErrorBox error="This run belongs to another project, or this page's address is not allowed." /></Card>;

  return (
    <Card>
      {live.state === null ? <Loading what="Connecting to the run" /> : (
        <div className="stack">
          <div className="run-head">
            <div>
              <div className="small muted">{RUN_KIND[kind] ?? kind} · run {runId}</div>
              <div className="run-stage" aria-live="polite">{stage(live, kind)}</div>
            </div>
            <div className="row">
              {CONNECTION[live.mode] && <span className="small muted">{CONNECTION[live.mode]}</span>}
              <RunStateBadge state={live.state} />
              {live.state === "running" && (live.paused
                ? <Button busy={aborting === "resume"} onClick={() => control("resume")}>Resume</Button>
                : <Button variant="ghost" busy={aborting === "pause"} onClick={() => control("pause")}>Pause</Button>)}
              {active && <Button variant="ghost" busy={aborting === "abort"} onClick={() => control("abort")}>Stop</Button>}
            </div>
          </div>
          {active && (
            <div className="row">
              <div className="progress" style={{ flex: 1 }} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                <span style={{ width: `${pct}%` }} />
              </div>
              <span className="small muted">{pct}%</span>
            </div>
          )}
          {live.state === "waiting_otp" && (live.help
            ? <HelpPrompt projectId={projectId} runId={runId} help={live.help} />
            : <OtpPrompt projectId={projectId} runId={runId} prompt={live.otpPrompt ?? "Type it here."} />)}
          <LevelSteps levels={live.levels} counts={live.levelCounts} />
          {hasResults && <SummaryTiles counts={live.counts} />}
          {appId != null && live.actions.length > 0 && (
            <ul className="action-strip" aria-label="Latest actions">
              {live.actions.map((a) => (
                <li key={a.id}>
                  {a.has_after ? <img src={workspaceApi.actionPictureUrl(projectId, appId, a.id, "after")} alt={`After: ${a.kind} ${a.element?.name ?? ""}`} />
                    : <div className="action-strip-blank" />}
                  <span className="small"><b>{a.kind}</b> {a.element?.name ?? ""}</span>
                  {a.status in ELEMENT && <Pill tone={ELEMENT[a.status as keyof typeof ELEMENT].tone}>{ELEMENT[a.status as keyof typeof ELEMENT].label}</Pill>}
                </li>
              ))}
            </ul>
          )}
          {live.error && <ErrorBox error={live.error} />}
          {abortErr != null && <ErrorBox error={abortErr} />}
          <details className="disclosure">
            <summary>Show what it's doing</summary>
            <pre className="log" ref={logRef} aria-label="Run log">{live.lines.join("\n") || "Nothing yet."}</pre>
          </details>
        </div>
      )}
    </Card>
  );
}
