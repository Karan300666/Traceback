import type { AskHandle, TurnHandler } from "@/lib/chat/chat-socket";
import { CHAT_MESSAGES } from "@/lib/messages";
import { notify } from "@/lib/notify";
import { nowMs, recordReplyTime } from "@/lib/telemetry/reply-timer";
import type { AnswerCheck, ChatMessage, Plan, Source, TurnEvent } from "@/lib/types";

/** Where a question is, from sending until its answer arrives. */
export type TurnPhase = "sending" | "planning" | "searching" | "answering" | "failed" | "lost";

export type TurnFailure =
  | { kind: "run_failed" }
  | { kind: "bad_message" }
  | { kind: "rate_limited"; retryAfter: number };

export interface TurnView {
  question: string;
  phase: TurnPhase;
  sources: Source[];
  failure: TurnFailure | null;
  lostReason: "dropped" | "replaced" | null;
  /** The answer text received so far while it streams; replaced by the full answer. */
  draft: string;
}

export interface ChatSnapshot {
  conversationId: string | null;
  messages: ChatMessage[];
  /** Keyed by the id of the user message the turn belongs to. */
  turns: Readonly<Record<string, TurnView>>;
}

export interface ChatSessionDeps {
  ask: (question: string, conversationId: string | null, handler: TurnHandler) => AskHandle;
  /** The first question of a new chat was accepted and its conversation exists. */
  onConversationStarted: (conversationId: string, question: string) => void;
  onAnswered: (conversationId: string) => void;
  onConversationMissing: (conversationId: string | null) => void;
}

const ACTIVE: ReadonlySet<TurnPhase> = new Set(["sending", "planning", "searching", "answering"]);

let localCounter = 0;

export function isActive(turn: TurnView): boolean {
  return ACTIVE.has(turn.phase);
}

/** One question at a time: nothing can be sent until the current answer arrives (or fails). */
export function canSend(snapshot: ChatSnapshot): boolean {
  return !Object.values(snapshot.turns).some(isActive);
}

/**
 * One open conversation's messages and running questions. Plain class with an immutable
 * snapshot, read in React through useSyncExternalStore.
 */
export class ChatSession {
  private snapshot: ChatSnapshot;
  private listeners = new Set<() => void>();
  private handles = new Map<string, AskHandle>();
  private plans = new Map<string, Plan>();
  /** When each question was sent (for chat_reply_client). */
  private sentAt = new Map<string, number>();
  private disposed = false;

  constructor(
    conversationId: string | null,
    messages: ChatMessage[],
    private readonly deps: ChatSessionDeps,
  ) {
    this.snapshot = { conversationId, messages, turns: {} };
  }

  getSnapshot = (): ChatSnapshot => this.snapshot;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** Returns false when the question was not sent (empty, or another one is being answered). */
  send = (question: string): boolean => {
    const text = question.trim();
    if (!text || this.disposed || !canSend(this.snapshot)) return false;

    const localId = `local-${++localCounter}`;
    this.sentAt.set(localId, nowMs());
    this.update({
      messages: [...this.snapshot.messages, { id: localId, role: "user", content: text }],
      turns: {
        ...this.snapshot.turns,
        [localId]: { question: text, phase: "sending", sources: [], failure: null, lostReason: null, draft: "" },
      },
    });
    const handle = this.deps.ask(text, this.snapshot.conversationId, (event) => this.onEvent(localId, event));
    this.handles.set(localId, handle);
    return true;
  };

  /** Run a failed question again as a new turn. The server already removed the failed one. */
  retry = (localId: string): void => {
    const turn = this.snapshot.turns[localId];
    if (!turn || turn.phase !== "failed") return;
    this.removeQuestion(localId);
    this.send(turn.question);
  };

  /** The view is mounted. Called from an effect, so it pairs with dispose() in Strict Mode. */
  attach = (): void => {
    this.disposed = false;
  };

  /** The view is going away: stop receiving events. Running questions finish on the server. */
  dispose = (): void => {
    this.disposed = true;
    for (const handle of this.handles.values()) handle.release();
    this.handles.clear();
  };

  // ---------- events ----------

  private onEvent(localId: string, event: TurnEvent): void {
    if (this.disposed) return;
    if (!this.snapshot.turns[localId]) {
      // After the answer the turn no longer blocks sending; it still gets the final citation
      // marks, then "done".
      if (event.type === "check_update") this.applyCheck(event.message_id, event.check);
      if (event.type === "done" || event.type === "error" || event.type === "connection_lost") this.finish(localId);
      return;
    }

    switch (event.type) {
      case "started": {
        if (this.snapshot.conversationId === null) {
          this.update({ conversationId: event.conversation_id });
          this.deps.onConversationStarted(event.conversation_id, this.snapshot.turns[localId].question);
        }
        this.patchTurn(localId, { phase: "planning" });
        return;
      }
      case "plan": {
        const plan: Plan = { route: event.route, reasoning: event.reasoning, steps: event.steps };
        this.plans.set(localId, plan);
        const sources = [...new Set(plan.steps.map((step) => step.source))];
        this.patchTurn(localId, { phase: "searching", sources });
        return;
      }
      case "answer_delta": {
        const turn = this.snapshot.turns[localId];
        this.patchTurn(localId, { phase: "answering", draft: turn.draft + event.text });
        return;
      }
      case "answer": {
        const sentAt = this.sentAt.get(localId);
        if (sentAt !== undefined) recordReplyTime(sentAt, event.turn_id, event.conversation_id);
        const answer: ChatMessage = {
          id: event.message_id,
          role: "assistant",
          answer: event.answer,
          route: event.route,
          plan: this.plans.get(localId) ?? null,
          sources: event.sources,
          check: event.check,
        };
        const messages = [...this.snapshot.messages];
        const index = messages.findIndex((message) => message.id === localId);
        messages.splice(index === -1 ? messages.length : index + 1, 0, answer);
        // The next question can be sent now; the handle stays until "done", for check_update.
        this.update({ messages, turns: this.withoutTurn(localId) });
        this.plans.delete(localId);
        this.sentAt.delete(localId);
        this.deps.onAnswered(event.conversation_id);
        return;
      }
      case "done":
        this.update({ turns: this.withoutTurn(localId) });
        this.finish(localId);
        return;
      case "connection_lost":
        // A half-streamed answer is dropped: the full one may still arrive in history.
        this.patchTurn(localId, { phase: "lost", lostReason: event.reason, draft: "" });
        this.finish(localId);
        if (event.reason === "replaced") notify.error(CHAT_MESSAGES.connectionLost, CHAT_MESSAGES.movedToOtherTab);
        else notify.error(CHAT_MESSAGES.connectionLost, CHAT_MESSAGES.connectionLostDetail);
        return;
      case "error":
        this.onError(localId, event.code, event.retry_after);
        return;
    }
  }

  private onError(localId: string, code: string, retryAfter: number | undefined): void {
    this.finish(localId);
    switch (code) {
      case "busy": // e.g. a question still running from another tab
        this.removeQuestion(localId);
        notify.error(CHAT_MESSAGES.busy);
        return;
      case "rate_limited": {
        const seconds = Math.max(1, Math.ceil(retryAfter ?? 1));
        this.patchTurn(localId, { phase: "failed", failure: { kind: "rate_limited", retryAfter: seconds }, draft: "" });
        notify.rateLimited(seconds);
        return;
      }
      case "conversation_not_found":
        this.removeQuestion(localId);
        notify.error(CHAT_MESSAGES.conversationNotFound);
        this.deps.onConversationMissing(this.snapshot.conversationId);
        return;
      case "run_failed":
        // The model may have stopped part-way: drop the text streamed so far.
        this.patchTurn(localId, { phase: "failed", failure: { kind: "run_failed" }, draft: "" });
        notify.error(CHAT_MESSAGES.runFailed, CHAT_MESSAGES.runFailedDetail);
        return;
      default: // bad_message, unknown_message_type
        this.patchTurn(localId, { phase: "failed", failure: { kind: "bad_message" }, draft: "" });
        notify.error(CHAT_MESSAGES.badMessage);
    }
  }

  // ---------- state helpers ----------

  private applyCheck(messageId: string, check: AnswerCheck): void {
    this.update({
      messages: this.snapshot.messages.map((message) =>
        message.id === messageId && message.role === "assistant" ? { ...message, check } : message,
      ),
    });
  }

  private finish(localId: string): void {
    this.handles.get(localId)?.release();
    this.handles.delete(localId);
    this.plans.delete(localId);
    this.sentAt.delete(localId);
  }

  private removeQuestion(localId: string): void {
    this.update({
      messages: this.snapshot.messages.filter((message) => message.id !== localId),
      turns: this.withoutTurn(localId),
    });
  }

  private withoutTurn(localId: string): Record<string, TurnView> {
    const turns = { ...this.snapshot.turns };
    delete turns[localId];
    return turns;
  }

  private patchTurn(localId: string, patch: Partial<TurnView>): void {
    const turn = this.snapshot.turns[localId];
    if (!turn) return;
    this.update({ turns: { ...this.snapshot.turns, [localId]: { ...turn, ...patch } } });
  }

  private update(patch: Partial<ChatSnapshot>): void {
    this.snapshot = { ...this.snapshot, ...patch };
    for (const listener of this.listeners) listener();
  }
}
