import { describe, expect, it } from "vitest";

import type { RunEvent } from "../../api/types";
import { MAX_SOCKET_FAILURES, RunStream, type SocketLike, type StreamMode } from "./runStream";
import { applyEvent, EMPTY, RECENT_ACTIONS } from "./useRunStream";

const log = (id: number, line: string): RunEvent => ({ id, type: "log", payload: { lines: [line] }, at: "" });
const state = (id: number, s: string): RunEvent =>
  ({ id, type: "state", payload: { state: s, done: 0, total: 0, error: null }, at: "" }) as RunEvent;

class FakeSocket implements SocketLike {
  onmessage: ((data: string) => void) | null = null;
  onclose: ((code: number) => void) | null = null;
  closed = false;
  constructor(public since: number) {}
  send(e: RunEvent) { this.onmessage?.(JSON.stringify(e)); }
  drop(code = 1006) { this.onclose?.(code); }
  close() { this.closed = true; }
}

function harness(pollResults: RunEvent[][] = []) {
  const sockets: FakeSocket[] = [];
  const timers: (() => void)[] = [];
  const polls: number[] = [];
  const got: RunEvent[] = [];
  const modes: StreamMode[] = [];
  const stream = new RunStream(
    {
      openSocket: (since) => { const s = new FakeSocket(since); sockets.push(s); return s; },
      fetchEvents: async (since) => { polls.push(since); return pollResults.shift() ?? []; },
      setTimer: (fn) => { timers.push(fn); return timers.length; },
      clearTimer: () => {},
    },
    (e) => got.push(e),
    (m) => modes.push(m),
  );
  const tick = () => timers.shift()?.();
  return { stream, sockets, timers, polls, got, modes, tick };
}

const flush = () => new Promise((r) => setTimeout(r, 0));

describe("RunStream", () => {
  it("delivers socket events in order and ends on a final state", () => {
    const h = harness();
    h.stream.start();
    h.sockets[0].send(state(1, "queued"));
    h.sockets[0].send(log(2, "step 1"));
    h.sockets[0].send(state(3, "done"));
    h.sockets[0].send(log(4, "after the end"));
    expect(h.got.map((e) => e.id)).toEqual([1, 2, 3]);
    expect(h.modes.at(-1)).toBe("ended");
    expect(h.sockets[0].closed).toBe(true);
  });

  it("reconnects with since = last id after a drop and drops duplicates", () => {
    const h = harness();
    h.stream.start();
    h.sockets[0].send(log(1, "a"));
    h.sockets[0].send(log(2, "b"));
    h.sockets[0].drop();
    expect(h.modes.at(-1)).toBe("reconnecting");
    h.tick();
    expect(h.sockets[1].since).toBe(2);
    h.sockets[1].send(log(2, "b again")); // server replay overlap
    h.sockets[1].send(log(3, "c"));
    expect(h.got.map((e) => e.id)).toEqual([1, 2, 3]);
  });

  it(`falls back to polling after ${MAX_SOCKET_FAILURES} failed connects, from the last id`, async () => {
    const h = harness([[log(6, "x")], [state(7, "done")]]);
    h.stream.start();
    h.sockets[0].send(log(5, "seen"));
    h.sockets[0].drop();
    h.tick();
    h.sockets[1].drop();
    h.tick();
    h.sockets[2].drop();
    expect(h.modes.at(-1)).toBe("polling");
    await flush();
    expect(h.polls).toEqual([5]);
    h.tick();
    await flush();
    expect(h.polls).toEqual([5, 6]);
    expect(h.got.map((e) => e.id)).toEqual([5, 6, 7]);
    expect(h.modes.at(-1)).toBe("ended");
    expect(h.timers).toHaveLength(0); // no more polling after the end
  });

  it("a message resets the failure count", () => {
    const h = harness();
    h.stream.start();
    for (let i = 0; i < 5; i++) {
      h.sockets[i].drop();
      h.tick();
      h.sockets[i + 1].send(log(i + 1, "ok"));
    }
    expect(h.modes).not.toContain("polling");
  });

  it.each([1008, 4404])("does not retry when the server refuses (%i)", (code) => {
    const h = harness();
    h.stream.start();
    h.sockets[0].drop(code);
    expect(h.modes.at(-1)).toBe("refused");
    expect(h.timers).toHaveLength(0);
  });

  it("stop() closes the socket and ignores late events", () => {
    const h = harness();
    h.stream.start();
    h.stream.stop();
    expect(h.sockets[0].closed).toBe(true);
    h.sockets[0].send(log(1, "late"));
    expect(h.got).toEqual([]);
  });
});

describe("applyEvent", () => {
  it("keeps the latest actions newest first and follows pause", () => {
    const action = (id: number): RunEvent => ({ id, type: "action", at: "",
      payload: { id, seq: id, kind: "tap", phase: "test", element: { name: `b${id}` }, status: "interacted", reason: "", has_after: true } });
    let live = EMPTY;
    for (let i = 1; i <= RECENT_ACTIONS + 2; i++) live = applyEvent(live, action(i));
    expect(live.actions.map((a) => a.id)).toEqual([8, 7, 6, 5, 4, 3]);
    live = applyEvent(live, { id: 99, type: "state", payload: { state: "running", done: 1, total: 2, error: null, paused: true }, at: "" });
    expect(live.paused).toBe(true);
  });
});
