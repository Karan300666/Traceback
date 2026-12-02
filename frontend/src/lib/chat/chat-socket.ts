import type { TicketResult } from "@/lib/actions/conversations";
import type { ServerEvent, TurnEvent } from "@/lib/types";

/**
 * The chat WebSocket, kept outside React so reconnects, timers and turn routing do not
 * depend on render timing. Matches backend app/api/routes/ws.py and app/realtime/*.
 *
 * Protocol notes:
 * - The server assigns turn_id and handles asks in order, so the first new turn_id in a
 *   started/error event belongs to the oldest ask that has not been matched yet.
 * - A running turn survives a dropped socket: the server sends its remaining events to the
 *   user's newest socket. Matched turns are therefore kept across reconnects.
 * - Turn events, in order: started, plan, answer_delta (zero or more pieces of the answer
 *   while it streams), answer (the full answer, which replaces the streamed text),
 *   check_update (final citation marks, only when answer.check.pending), done. error can
 *   replace the rest at any point; the streamed text is then dropped. After answer the
 *   next question may be sent, so events of two turns can interleave (each has its turn_id).
 */

export type SocketStatus =
  | "stopped" // not started, or the chat area was left
  | "connecting"
  | "open"
  | "reconnecting" // waiting to retry after a drop
  | "idle" // closed by the server after inactivity (4002); reconnects on the next ask
  | "replaced" // another tab took over (4001); reconnects only when the user asks
  | "failed" // gave up (bad configuration, or repeated rejections)
  | "unreachable"; // stopped retrying after MAX_RECONNECT_ATTEMPTS drops in a row; asking, focus or going online retries

export type TurnHandler = (event: TurnEvent) => void;

export interface AskHandle {
  /** Stop delivering events to this handler (the view went away). The turn keeps running. */
  release: () => void;
}

interface PendingAsk {
  payload: string;
  handler: TurnHandler | null;
  sent: boolean;
}

interface ActiveTurn {
  handler: TurnHandler | null;
  lastEventAt: number;
}

const CLOSE_REPLACED = 4001;
const CLOSE_IDLE = 4002;
const CLOSE_POLICY = 1008;
const CLOSE_NORMAL = 1000;
const CLOSE_NO_PONG = 4000; // sent by us when the server stops answering pings

const PING_INTERVAL_MS = 60_000;
const PONG_TIMEOUT_MS = 15_000;
const BACKOFF_BASE_MS = 1_000;
const BACKOFF_MAX_MS = 30_000;
const MAX_POLICY_FAILURES = 3;
const MAX_RECONNECT_ATTEMPTS = 6; // about 30 to 60 s of backoff before the chat says the server is down
const TURN_SILENCE_MS = 180_000; // a running turn with no event for this long is considered lost
const WATCHDOG_INTERVAL_MS = 15_000;

const FIRST_EVENT_TYPES = new Set(["started", "error"]);
const TERMINAL_EVENT_TYPES = new Set(["done", "error"]);

export interface ChatSocketOptions {
  url: string | undefined;
  getTicket: () => Promise<TicketResult>;
  onUnauthorized: () => void;
}

export class ChatSocket {
  private status: SocketStatus = "stopped";
  private statusListeners = new Set<() => void>();
  private ws: WebSocket | null = null;
  private connecting = false;
  private generation = 0;
  private attempt = 0;
  private policyFailures = 0;
  private unmatched: PendingAsk[] = [];
  private turns = new Map<string, ActiveTurn>();
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private pongTimer: ReturnType<typeof setTimeout> | null = null;
  private watchdogTimer: ReturnType<typeof setInterval> | null = null;

  constructor(private readonly options: ChatSocketOptions) {}

  // ---------- React bindings (useSyncExternalStore) ----------

  getStatus = (): SocketStatus => this.status;

  subscribe = (listener: () => void): (() => void) => {
    this.statusListeners.add(listener);
    return () => this.statusListeners.delete(listener);
  };

  // ---------- lifecycle ----------

  start = (): void => {
    if (this.status !== "stopped") return;
    if (!this.options.url) {
      this.setStatus("failed");
      return;
    }
    document.addEventListener("visibilitychange", this.onVisibilityChange);
    window.addEventListener("online", this.onOnline);
    this.watchdogTimer = setInterval(this.checkSilentTurns, WATCHDOG_INTERVAL_MS);
    this.setStatus("connecting");
    void this.connect();
  };

  stop = (): void => {
    this.generation++;
    document.removeEventListener("visibilitychange", this.onVisibilityChange);
    window.removeEventListener("online", this.onOnline);
    this.clearRetry();
    this.stopPing();
    if (this.watchdogTimer) clearInterval(this.watchdogTimer);
    this.watchdogTimer = null;
    const ws = this.ws;
    this.ws = null;
    this.connecting = false;
    ws?.close(CLOSE_NORMAL);
    this.unmatched = [];
    this.turns.clear();
    this.setStatus("stopped");
  };

  /** A user action ("Use here", "Try again"): connect now, even after 4001 or a failure. */
  reconnect = (): void => {
    if (this.status === "stopped") return;
    this.policyFailures = 0;
    this.connectNow();
  };

  // ---------- asking ----------

  ask = (question: string, conversationId: string | null, handler: TurnHandler): AskHandle => {
    const pending: PendingAsk = {
      payload: JSON.stringify({ type: "ask", question, conversation_id: conversationId }),
      handler,
      sent: false,
    };
    this.unmatched.push(pending);
    if (this.isOpen()) {
      this.flush();
    } else if (this.status !== "replaced" && this.status !== "stopped") {
      // Idle (4002), waiting to retry, or failed: asking is the signal to connect now.
      if (this.status !== "connecting") this.connectNow();
    }
    return {
      release: () => {
        pending.handler = null;
        for (const turn of this.turns.values()) if (turn.handler === handler) turn.handler = null;
      },
    };
  };

  // ---------- connecting ----------

  private isOpen(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN;
  }

  private connectNow(): void {
    this.clearRetry();
    this.attempt = 0;
    if (this.ws || this.connecting) return;
    this.setStatus("connecting");
    void this.connect();
  }

  private async connect(): Promise<void> {
    if (this.ws || this.connecting || this.status === "stopped") return;
    const generation = this.generation;
    this.connecting = true;

    let ticket: TicketResult;
    try {
      ticket = await this.options.getTicket();
    } catch {
      ticket = { ok: false, reason: "unavailable" };
    }
    if (generation !== this.generation) return; // stopped meanwhile
    this.connecting = false;

    if (!ticket.ok) {
      if (ticket.reason === "unauthorized") {
        this.setStatus("failed");
        this.options.onUnauthorized();
      } else {
        this.scheduleReconnect(ticket.retryAfter ? ticket.retryAfter * 1000 : undefined);
      }
      return;
    }

    let ws: WebSocket;
    try {
      ws = new WebSocket(`${this.options.url}?ticket=${encodeURIComponent(ticket.ticket)}`);
    } catch {
      this.setStatus("failed"); // malformed NEXT_PUBLIC_WS_URL
      return;
    }
    this.ws = ws;
    ws.onopen = () => this.handleOpen(ws);
    ws.onmessage = (message) => this.handleMessage(ws, message);
    ws.onclose = (event) => this.handleClose(ws, event.code);
  }

  private handleOpen(ws: WebSocket): void {
    if (ws !== this.ws) return;
    this.attempt = 0;
    this.policyFailures = 0;
    this.setStatus("open");
    this.startPing();
    this.flush();
  }

  private handleClose(ws: WebSocket, code: number): void {
    if (ws !== this.ws) return; // an old socket we already replaced or stopped
    this.ws = null;
    this.stopPing();

    // Asks we sent but the server never acknowledged cannot be matched safely any more.
    this.failSentUnmatched(code === CLOSE_REPLACED ? "replaced" : "dropped");

    if (code === CLOSE_REPLACED) {
      // The other tab now receives this user's events, including our running turns.
      for (const [turnId, turn] of this.turns) {
        turn.handler?.({ type: "connection_lost", reason: "replaced" });
        this.turns.delete(turnId);
      }
      this.setStatus("replaced");
      return;
    }
    if (code === CLOSE_IDLE) {
      this.setStatus("idle");
      if (this.unmatched.length > 0) this.connectNow();
      return;
    }
    if (code === CLOSE_POLICY) {
      this.policyFailures++;
      if (this.policyFailures >= MAX_POLICY_FAILURES) {
        this.setStatus("failed"); // usually FRONTEND_ORIGIN does not match this page
        return;
      }
    }
    this.scheduleReconnect();
  }

  private scheduleReconnect(delayMs?: number): void {
    if (this.status === "stopped") return;
    this.clearRetry();
    if (this.attempt >= MAX_RECONNECT_ATTEMPTS) {
      // Retrying forever helps no one: show the "server is down" banner instead.
      this.setStatus("unreachable");
      return;
    }
    const backoff = Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** this.attempt);
    const delay = delayMs ?? backoff * (0.5 + Math.random() * 0.5);
    this.attempt++;
    this.setStatus("reconnecting");
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      void this.connect();
    }, delay);
  }

  private clearRetry(): void {
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.retryTimer = null;
  }

  private onVisibilityChange = (): void => {
    if (document.visibilityState !== "visible") return;
    // Never after 4001: only the user may take the connection back from the other tab.
    if (
      this.status === "idle" ||
      this.status === "reconnecting" ||
      this.status === "failed" ||
      this.status === "unreachable"
    ) {
      this.connectNow();
    }
  };

  private onOnline = (): void => {
    if (this.status === "reconnecting" || this.status === "unreachable") this.connectNow();
  };

  // ---------- keep-alive ----------

  private hasRunningQuestion(): boolean {
    return this.turns.size > 0 || this.unmatched.some((ask) => ask.sent);
  }

  private startPing(): void {
    this.stopPing();
    this.pingTimer = setInterval(() => {
      // Hidden, unused tabs stop pinging so the server can close them (4002).
      if (document.visibilityState !== "visible" && !this.hasRunningQuestion()) return;
      if (!this.isOpen() || this.pongTimer) return;
      this.ws?.send(JSON.stringify({ type: "ping" }));
      this.pongTimer = setTimeout(() => {
        this.pongTimer = null;
        this.ws?.close(CLOSE_NO_PONG); // half-open connection: treat as a drop
      }, PONG_TIMEOUT_MS);
    }, PING_INTERVAL_MS);
  }

  private stopPing(): void {
    if (this.pingTimer) clearInterval(this.pingTimer);
    if (this.pongTimer) clearTimeout(this.pongTimer);
    this.pingTimer = null;
    this.pongTimer = null;
  }

  // ---------- routing events to turns ----------

  private flush(): void {
    if (!this.isOpen()) return;
    for (const ask of this.unmatched) {
      if (ask.sent) continue;
      this.ws?.send(ask.payload);
      ask.sent = true;
    }
  }

  private handleMessage(ws: WebSocket, message: MessageEvent): void {
    if (ws !== this.ws) return;
    let event: ServerEvent;
    try {
      event = JSON.parse(String(message.data)) as ServerEvent;
    } catch {
      return;
    }
    if (!event || typeof event !== "object" || typeof event.type !== "string") return;

    if (event.type === "pong") {
      if (this.pongTimer) clearTimeout(this.pongTimer);
      this.pongTimer = null;
      return;
    }

    if (event.type === "error" && !event.turn_id) {
      // bad_message has no turn_id; it answers our oldest unacknowledged ask.
      if (event.code === "bad_message") this.takeOldestSent()?.handler?.(event);
      return;
    }

    const turnId = "turn_id" in event ? event.turn_id : undefined;
    if (!turnId) return;

    let turn = this.turns.get(turnId);
    if (!turn) {
      // Only a turn's first event can introduce it; anything else is for another tab or view.
      if (!FIRST_EVENT_TYPES.has(event.type)) return;
      const ask = this.takeOldestSent();
      if (!ask) return;
      turn = { handler: ask.handler, lastEventAt: Date.now() };
      this.turns.set(turnId, turn);
    }
    turn.lastEventAt = Date.now();
    if (TERMINAL_EVENT_TYPES.has(event.type)) this.turns.delete(turnId);
    turn.handler?.(event);
  }

  private takeOldestSent(): PendingAsk | undefined {
    const index = this.unmatched.findIndex((ask) => ask.sent);
    return index === -1 ? undefined : this.unmatched.splice(index, 1)[0];
  }

  private failSentUnmatched(reason: "dropped" | "replaced"): void {
    const sent = this.unmatched.filter((ask) => ask.sent);
    this.unmatched = this.unmatched.filter((ask) => !ask.sent);
    for (const ask of sent) ask.handler?.({ type: "connection_lost", reason });
  }

  private checkSilentTurns = (): void => {
    const now = Date.now();
    for (const [turnId, turn] of this.turns) {
      if (now - turn.lastEventAt < TURN_SILENCE_MS) continue;
      this.turns.delete(turnId);
      turn.handler?.({ type: "connection_lost", reason: "dropped" });
    }
  };

  private setStatus(status: SocketStatus): void {
    if (this.status === status) return;
    this.status = status;
    for (const listener of this.statusListeners) listener();
  }
}
