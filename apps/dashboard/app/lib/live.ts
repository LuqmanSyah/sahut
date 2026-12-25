import { record } from "./guard";

type LiveEvent = { type: string; conversation_id?: unknown };
type Listener = {
  onEvent: (event: LiveEvent) => void;
  onOnline: (online: boolean) => void;
};
type Transport = Pick<WebSocket, "onopen" | "onmessage" | "onclose" | "close">;
type Clock = {
  setTimeout(task: () => void, ms: number): number;
  clearTimeout(id?: number): void;
  addEventListener(type: "online", task: () => void): void;
  removeEventListener(type: "online", task: () => void): void;
};

/** Sambungkan ke /ws/admin dan sambung ulang dengan jeda yang makin panjang (PRD 8.4). */
export function connect(
  { onEvent, onOnline }: Listener,
  clock: Clock = window,
  create: () => Transport = () => new WebSocket("/ws/admin"),
  random = Math.random,
) {
  let socket: Transport | undefined;
  let retry: number | undefined;
  let failures = 0;

  function open() {
    clock.clearTimeout(retry);
    if (socket) return;
    const current = create();
    socket = current;
    current.onopen = () => {
      failures = 0;
      onOnline(true);
    };
    current.onmessage = (event) => {
      let data: unknown;
      try {
        data = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (record(data) && typeof data.type === "string")
        onEvent({ type: data.type, conversation_id: data.conversation_id });
    };
    current.onclose = () => {
      if (socket !== current) return;
      socket = undefined;
      retry = clock.setTimeout(
        open,
        Math.min(30_000, 1000 * 2 ** failures++) + random() * 250,
      );
      onOnline(false);
    };
  }

  clock.addEventListener("online", open);
  open();
  return () => {
    clock.removeEventListener("online", open);
    clock.clearTimeout(retry);
    const current = socket;
    socket = undefined;
    current?.close();
  };
}
