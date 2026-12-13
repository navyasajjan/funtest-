/**
 * A run's live event feed (PLAN §5): WebSocket first; on a drop, reconnect with `since` (no gaps, no
 * duplicates); after 3 failed connects in a row, poll GET .../events instead. Stops at the run's end state.
 * Pure logic with injected I/O, so it is unit-tested without a browser.
 */
import { END_STATES, type RunEvent, type RunState } from "../../api/types";

export interface SocketLike {
  onmessage: ((data: string) => void) | null;
  onclose: ((code: number) => void) | null;
  close(): void;
}

export interface StreamDeps {
  openSocket(since: number): SocketLike;
  fetchEvents(since: number): Promise<RunEvent[]>;
  setTimer(fn: () => void, ms: number): unknown;
  clearTimer(handle: unknown): void;
}

export type StreamMode = "connecting" | "live" | "reconnecting" | "polling" | "ended" | "refused";

export const MAX_SOCKET_FAILURES = 3;
export const POLL_MS = 2000;
const REFUSED_CODES = new Set([1008, 4404]); // bad origin / not this project's run: retrying won't help
export const backoffMs = (failures: number) => Math.min(500 * 2 ** (failures - 1), 4000);

export class RunStream {
  private lastId = 0;
  private failures = 0;
  private socket: SocketLike | null = null;
  private timer: unknown = null;
  private mode: StreamMode = "connecting";

  constructor(
    private deps: StreamDeps,
    private onEvent: (e: RunEvent) => void,
    private onMode: (m: StreamMode) => void = () => {},
  ) {}

  start(): void {
    this.connect();
  }

  stop(): void {
    this.clear();
    if (this.mode !== "ended" && this.mode !== "refused") this.setMode("ended");
  }

  private setMode(m: StreamMode) {
    this.mode = m;
    this.onMode(m);
  }

  private get finished() {
    return this.mode === "ended" || this.mode === "refused";
  }

  private clear() {
    if (this.timer !== null) this.deps.clearTimer(this.timer);
    this.timer = null;
    const s = this.socket;
    this.socket = null;
    if (s) {
      s.onclose = null;
      s.onmessage = null;
      s.close();
    }
  }

  private deliver(e: RunEvent) {
    if (this.finished || e.id <= this.lastId) return;
    this.lastId = e.id;
    this.onEvent(e);
    if (e.type === "state" && END_STATES.includes((e.payload as { state: RunState }).state)) {
      this.clear();
      this.setMode("ended");
    }
  }

  private connect() {
    if (this.finished) return;
    const s = this.deps.openSocket(this.lastId);
    this.socket = s;
    s.onmessage = (data) => {
      this.failures = 0;
      if (this.mode !== "live") this.setMode("live");
      this.deliver(JSON.parse(data) as RunEvent);
    };
    s.onclose = (code) => {
      this.socket = null;
      if (this.finished) return;
      if (REFUSED_CODES.has(code)) return this.setMode("refused");
      this.failures += 1;
      if (this.failures >= MAX_SOCKET_FAILURES) return this.poll();
      this.setMode("reconnecting");
      this.timer = this.deps.setTimer(() => this.connect(), backoffMs(this.failures));
    };
  }

  private poll() {
    if (this.finished) return;
    if (this.mode !== "polling") this.setMode("polling");
    this.deps
      .fetchEvents(this.lastId)
      .then((evs) => evs.forEach((e) => this.deliver(e)))
      .catch(() => {}) // a failed poll just waits for the next one
      .finally(() => {
        if (!this.finished) this.timer = this.deps.setTimer(() => this.poll(), POLL_MS);
      });
  }
}
