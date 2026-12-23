import { ApiError, type Input, widgetApi } from "./api";
import { connect } from "./socket";
import {
  blocked,
  initial,
  lastSeq,
  lengthOf,
  loadingError,
  reduce,
  type State,
  tooLong,
  typing,
} from "./state";
import { storage } from "./storage";

function uuid() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (Number(bytes[6]) & 15) | 64;
  bytes[8] = (Number(bytes[8]) & 63) | 128;
  return [...bytes]
    .map(
      (b, i) =>
        ([4, 6, 8, 10].includes(i) ? "-" : "") +
        b.toString(16).padStart(2, "0"),
    )
    .join("");
}

export function controller(origin: string) {
  const api = widgetApi(origin),
    saved = storage(origin);
  let token = saved.token();
  let state: State = { ...initial, lastRead: token ? saved.lastRead() : 0 };
  const listeners = new Set<() => void>();
  let socket: ReturnType<typeof connect> | undefined;
  let grace: number | undefined,
    watch: number | undefined,
    tick: number | undefined;
  let posting: AbortController | undefined;
  let statusVersion = 0;
  let stoppedDuringPost = false;
  function dispatch(action: Parameters<typeof reduce>[1]) {
    const before = state;
    state = reduce(state, action);
    if (state.open && !document.hidden && lastSeq(state) > state.lastRead) {
      state = { ...state, lastRead: lastSeq(state) };
      saved.read(state.lastRead);
    }
    if (state.pending && !before.pending) stoppedDuringPost = false;
    if (!typing(state)) window.clearTimeout(watch);
    else if (before.pending && !state.pending && stoppedDuringPost)
      watchReply(2000);
    else if (
      !typing(before) ||
      (!state.pending && lastSeq(before) !== lastSeq(state))
    )
      watchReply(30000);
    for (const listener of listeners) listener();
  }
  function patch(values: Partial<State>) {
    dispatch({ type: "patch", values });
  }
  function expire() {
    posting?.abort();
    posting = undefined;
    socket?.close();
    socket = undefined;
    window.clearTimeout(grace);
    window.clearInterval(tick);
    token = undefined;
    saved.clear();
    dispatch({ type: "reject", status: 401, message: "" });
  }
  function watchReply(delay: number) {
    window.clearTimeout(watch);
    watch = window.setTimeout(async () => {
      const current = token,
        seq = lastSeq(state);
      await sync();
      if (
        current === token &&
        seq === lastSeq(state) &&
        typing(state) &&
        !state.pending
      )
        dispatch({ type: "timeout" });
    }, delay);
  }
  async function sync() {
    const current = token,
      version = statusVersion;
    if (!current) return;
    try {
      // Saat koneksi putus, POST bisa memberi seq yang melompati balasan admin.
      const gap = state.messages.findIndex((m, i) => m.seq !== i + 1);
      const data = await api.getConversation(
        current,
        gap < 0 ? lastSeq(state) : gap,
      );
      if (current !== token) return;
      if (version === statusVersion) {
        statusVersion++;
        patch({ status: data.status, hours: data.business_hours });
      }
      dispatch({ type: "receive", messages: data.messages });
    } catch (e) {
      if (current === token && e instanceof ApiError && e.status === 401)
        expire();
    }
  }
  function listen(current: string) {
    grace = window.setTimeout(() => patch({ reconnecting: true }), 1000);
    socket = connect(origin, current, {
      poll: sync,
      onUnauthorized: sync,
      onDisconnect() {
        patch({ reconnecting: true });
      },
      onEvent(event) {
        switch (event.type) {
          case "auth.ok":
            window.clearTimeout(grace);
            statusVersion++;
            patch({ reconnecting: false, status: event.data.status });
            void sync();
            break;
          case "conversation.status_changed":
            statusVersion++;
            patch({
              status: event.data.status,
              hours: event.data.business_hours ?? state.hours,
            });
            break;
          case "message.created":
            dispatch({ type: "receive", messages: [event.data] });
            break;
          case "ai.typing":
            if (!event.data.is_typing && typing(state)) {
              if (state.pending) stoppedDuringPost = true;
              else watchReply(2000);
            }
        }
      },
    });
  }
  async function load() {
    const current = token;
    patch({ phase: "loading", error: "" });
    try {
      const config = await api.getConfig();
      if (token !== current) return;
      patch({ config, hours: config.business_hours });
      if (current) {
        const data = await api.getConversation(current, 0);
        if (token !== current) return;
        dispatch({ type: "receive", messages: data.messages, history: true });
        patch({ status: data.status, hours: data.business_hours });
        listen(current);
      }
      // Fokus sudah di kolom pesan, jadi pemberitahuan perlu dibacakan (FR-21).
      patch({
        phase: "ready",
        announcement: current ? "" : `${config.greeting} ${config.notice}`,
      });
    } catch (e) {
      if (current !== token) return;
      if (e instanceof ApiError && e.status === 401 && current) {
        expire();
        if (state.config) return;
      }
      patch({ phase: "error", error: loadingError });
    }
  }
  function countdown(seconds: number) {
    const end = Date.now() + seconds * 1000;
    tick = window.setInterval(() => {
      const remaining = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      if (!remaining) window.clearInterval(tick);
      if (remaining !== state.remaining) dispatch({ type: "tick", remaining });
    }, 250);
  }
  async function send(source?: Input | string) {
    if (blocked(state) || (!source && tooLong(state))) return;
    const input =
      typeof source === "object"
        ? source
        : { body: source ?? state.draft, client_message_id: uuid() };
    if (!lengthOf(input.body)) {
      patch({ error: "Tulis pertanyaan dulu." });
      return;
    }
    const current = token;
    const reopening = state.status === "resolved";
    dispatch({ type: "send", input, keepDraft: source !== undefined });
    try {
      if (current) {
        posting = new AbortController();
        const { message } = await api.sendMessage(current, input, posting);
        if (current !== token) return;
        statusVersion++;
        dispatch({
          type: "sent",
          message,
          status:
            reopening && state.status === "resolved"
              ? "ai_active"
              : state.status,
        });
      } else {
        const data = await api.createConversation(input);
        if (current !== token) return;
        token = data.token;
        saved.saveToken(token);
        dispatch({ type: "sent", message: data.message, status: data.status });
        listen(token);
      }
    } catch (e) {
      if (current !== token) return;
      if (!(e instanceof ApiError)) {
        dispatch({ type: "reject", status: 0, message: "" });
        return;
      }
      if (e.status === 401) {
        expire();
        return;
      }
      dispatch({
        type: "reject",
        status: e.status,
        message: e.message,
        seconds: e.retryAfter,
      });
      if (e.status === 429) countdown(e.retryAfter);
      if (e.status === 409) void sync();
    } finally {
      if (current === token) posting = undefined;
    }
  }
  document.addEventListener("visibilitychange", () => patch({}));
  if (token) void load();
  return {
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    getSnapshot: () => state,
    toggle(open: boolean) {
      patch({ open, announcement: "" });
      if (open && state.phase === "idle") void load();
    },
    retry: load,
    send,
    edit(draft: string) {
      patch({ draft, error: state.remaining ? state.error : "" });
    },
  };
}
export type Controller = ReturnType<typeof controller>;
