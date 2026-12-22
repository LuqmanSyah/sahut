import {
  type Hours,
  isHours,
  isMessage,
  isStatus,
  type Message,
  positive,
  record,
  type Status,
} from "./api";

type SocketEvent =
  | { type: "message.created"; data: Message }
  | { type: "ai.typing"; data: { is_typing: boolean } }
  | {
      type: "conversation.status_changed";
      data: { status: Status; business_hours?: Hours };
    }
  | { type: "auth.ok"; data: { status: Status; last_seq: number } };

export function isEvent(v: unknown): v is SocketEvent {
  if (!record(v) || typeof v.conversation_id !== "string" || !record(v.data))
    return false;
  const d = v.data;
  switch (v.type) {
    case "message.created":
      return isMessage(d);
    case "ai.typing":
      return typeof d.is_typing === "boolean";
    case "conversation.status_changed":
      return (
        isStatus(d.status) &&
        (d.business_hours === undefined || isHours(d.business_hours))
      );
    case "auth.ok":
      return isStatus(d.status) && (positive(d.last_seq) || d.last_seq === 0);
    default:
      return false;
  }
}
type Callbacks = {
  onEvent: (event: SocketEvent) => void;
  onDisconnect: () => void;
  onUnauthorized: () => void;
  poll: () => void;
};

type Clock = {
  setTimeout(task: () => void, ms: number): number;
  clearTimeout(id?: number): void;
  setInterval(task: () => void, ms: number): number;
  clearInterval(id?: number): void;
  addEventListener(type: "online", task: () => void): void;
  removeEventListener(type: "online", task: () => void): void;
};
type Transport = Pick<
  WebSocket,
  "onopen" | "onmessage" | "onclose" | "send" | "close"
>;

export function connect(
  origin: string,
  token: string,
  callbacks: Callbacks,
  clock: Clock = window,
  create: (url: string) => Transport = (url: string) => new WebSocket(url),
  random = Math.random,
) {
  const url = new URL("/ws/widget", origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  let socket: Transport | undefined;
  let retry: number | undefined,
    poll: number | undefined,
    deadline: number | undefined;
  let failures = 0,
    authenticated = false;
  function disconnect(code: number) {
    clock.clearTimeout(deadline);
    socket = undefined;
    authenticated = false;
    failures++;
    if (failures === 3) poll = clock.setInterval(callbacks.poll, 10000);
    retry = clock.setTimeout(
      start,
      Math.min(30000, 1000 * 2 ** (failures - 1)) + random() * 250,
    );
    callbacks.onDisconnect();
    if (code === 4401) callbacks.onUnauthorized();
  }
  function start() {
    if (authenticated) return;
    clock.clearTimeout(retry);
    clock.clearTimeout(deadline);
    const old = socket;
    socket = undefined;
    old?.close();
    let ws: Transport;
    try {
      ws = create(url.href);
    } catch {
      disconnect(0);
      return;
    }
    socket = ws;
    deadline = clock.setTimeout(() => ws.close(), 10000);
    ws.onopen = () => {
      if (ws === socket) ws.send(JSON.stringify({ type: "auth", token }));
    };
    ws.onclose = (e) => {
      if (ws === socket) disconnect(e.code);
    };
    ws.onmessage = (e) => {
      if (ws !== socket || typeof e.data !== "string") return;
      let event: unknown;
      try {
        event = JSON.parse(e.data);
      } catch {
        return;
      }
      if (!isEvent(event)) return;
      if (event.type === "auth.ok") {
        clock.clearTimeout(deadline);
        clock.clearInterval(poll);
        failures = 0;
        authenticated = true;
      }
      if (authenticated) callbacks.onEvent(event);
    };
  }
  clock.addEventListener("online", start);
  start();
  return {
    close() {
      clock.removeEventListener("online", start);
      clock.clearInterval(poll);
      clock.clearTimeout(retry);
      clock.clearTimeout(deadline);
      const old = socket;
      socket = undefined;
      old?.close();
    },
  };
}
