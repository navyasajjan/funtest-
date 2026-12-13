import { useEffect, useState } from "react";

import { runSocketUrl, runsApi } from "../../api/runs";
import type { ActionPayload, HelpPayload, RunEvent, LevelPayload, LogPayload, ResultPayload, ResultStatus, RunState, StatePayload } from "../../api/types";
import { RunStream, type SocketLike, type StreamMode } from "./runStream";

export interface LiveRun {
  state: RunState | null;
  done: number;
  total: number;
  error: string | null;
  lines: string[];
  counts: Partial<Record<ResultStatus, number>>;
  otpPrompt: string | null;
  help: HelpPayload | null; // the run is stuck and asks what to press
  mode: StreamMode;
  levels: Record<number, LevelPayload>; // a level run: each level's state and record, as it goes
  levelCounts: Record<number, Partial<Record<ResultStatus, number>>>;
  paused: boolean;
  actions: ActionPayload[]; // the latest recorded actions, newest first
}

function browserSocket(url: string): SocketLike {
  const ws = new WebSocket(url);
  const s: SocketLike = { onmessage: null, onclose: null, close: () => ws.close() };
  ws.onmessage = (e) => s.onmessage?.(String(e.data));
  ws.onclose = (e) => s.onclose?.(e.code);
  return s;
}

export const EMPTY: LiveRun = { state: null, done: 0, total: 0, error: null, lines: [], counts: {}, otpPrompt: null, help: null, mode: "connecting", levels: {}, levelCounts: {}, paused: false, actions: [] };
export const RECENT_ACTIONS = 6;

/** Live state + log of one run, fed by RunStream (WebSocket, reconnect, polling fallback). */
export function useRunStream(projectId: number, runId: number): LiveRun {
  const [live, setLive] = useState<LiveRun>(EMPTY);

  useEffect(() => {
    setLive(EMPTY);
    const stream = new RunStream(
      {
        openSocket: (since) => browserSocket(runSocketUrl(projectId, runId, since)),
        fetchEvents: (since) => runsApi.events(projectId, runId, since),
        setTimer: (fn, ms) => window.setTimeout(fn, ms),
        clearTimer: (h) => window.clearTimeout(h as number),
      },
      (e) => setLive((cur) => applyEvent(cur, e)),
      (mode) => setLive((cur) => ({ ...cur, mode })),
    );
    stream.start();
    return () => stream.stop();
  }, [projectId, runId]);

  return live;
}

/** One event folded into the live view (pure, so it is unit-tested). */
export function applyEvent(cur: LiveRun, e: RunEvent): LiveRun {
  if (e.type === "state") {
    const p = e.payload as StatePayload;
    return { ...cur, state: p.state, done: p.done, total: p.total, error: p.error, paused: p.paused ?? cur.paused };
  }
  if (e.type === "otp_required") return { ...cur, otpPrompt: String((e.payload as { prompt?: string }).prompt ?? ""), help: null };
  if (e.type === "help_required") return { ...cur, help: e.payload as unknown as HelpPayload, otpPrompt: null };
  if (e.type === "help_answered") return { ...cur, help: null };
  if (e.type === "result") {
    const { status: st, level } = e.payload as unknown as ResultPayload;
    const levelCounts = level == null ? cur.levelCounts
      : { ...cur.levelCounts, [level]: { ...cur.levelCounts[level], [st]: (cur.levelCounts[level]?.[st] ?? 0) + 1 } };
    return { ...cur, counts: { ...cur.counts, [st]: (cur.counts[st] ?? 0) + 1 }, levelCounts };
  }
  if (e.type === "levels") {
    const list = (e.payload as { levels: LevelPayload[] }).levels;
    return { ...cur, levels: Object.fromEntries(list.map((l) => [l.level, { ...l, stats: {} }])) };
  }
  if (e.type === "level") {
    const l = e.payload as unknown as LevelPayload;
    return { ...cur, levels: { ...cur.levels, [l.level]: l } };
  }
  if (e.type === "action") return { ...cur, actions: [e.payload as unknown as ActionPayload, ...cur.actions].slice(0, RECENT_ACTIONS) };
  if (e.type === "log") return { ...cur, lines: [...cur.lines, ...(e.payload as LogPayload).lines].slice(-2000) };
  return cur;
}
