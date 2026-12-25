import { expect, test } from "bun:test";
import { connect } from "../../app/lib/live";

function setup() {
  const timers = new Map<number, () => void>();
  let online: (() => void) | undefined;
  let id = 0;
  const delays: number[] = [];
  const clock = {
    setTimeout(task: () => void, ms: number) {
      delays.push(ms);
      timers.set(++id, task);
      return id;
    },
    clearTimeout(id?: number) {
      if (id !== undefined) timers.delete(id);
    },
    addEventListener(_: string, task: () => void) {
      online = task;
    },
    removeEventListener(_: string, task: () => void) {
      if (online === task) online = undefined;
    },
  };
  const events: unknown[] = [];
  const states: boolean[] = [];
  const sockets: WebSocket[] = [];
  function create() {
    const socket: WebSocket = Object.create(null);
    socket.close = () => socket.onclose?.(new CloseEvent("close"));
    sockets.push(socket);
    return socket;
  }
  const stop = connect(
    {
      onEvent: (event) => events.push(event),
      onOnline: (value) => states.push(value),
    },
    clock,
    create,
    () => 0,
  );
  return {
    events,
    states,
    sockets,
    stop,
    delays,
    timers,
    online: () => online?.(),
    current() {
      const socket = sockets.at(-1);
      if (!socket) throw Error("Belum ada sambungan");
      return socket;
    },
    tick() {
      expect(timers.size).toBe(1);
      for (const [key, task] of timers) {
        timers.delete(key);
        task();
        break;
      }
    },
  };
}

test("event diteruskan dan pesan bukan JSON diabaikan", () => {
  const live = setup();
  const socket = live.current();
  const event = { type: "message.created", conversation_id: "c" };
  socket.onmessage?.(new MessageEvent("message", { data: "{" }));
  socket.onmessage?.(
    new MessageEvent("message", {
      data: JSON.stringify({ ...event, data: {} }),
    }),
  );
  expect(live.events).toEqual([event]);
  live.stop();
});

test("jeda sambung ulang bertambah sampai 30 detik dan kembali ke satu detik setelah tersambung", () => {
  const live = setup();
  for (const seconds of [1, 2, 4, 8, 16, 30, 30]) {
    const socket = live.current();
    socket.close();
    expect(live.delays.at(-1)).toBe(seconds * 1000);
    live.tick();
    expect(live.current()).not.toBe(socket);
  }
  live.current().onopen?.(new Event("open"));
  expect(live.states.at(-1)).toBe(true);
  live.current().close();
  expect(live.states.at(-1)).toBe(false);
  expect(live.delays.at(-1)).toBe(1000);
  live.stop();
  expect(live.timers.size).toBe(0);
});

test("online segera menyambung sekali dan penutupan tidak memicu onOnline atau sambungan baru", () => {
  const live = setup();
  live.current().close();
  live.online();
  live.online();
  expect(live.sockets).toHaveLength(2);
  expect(live.timers.size).toBe(0);
  live.current().onopen?.(new Event("open"));
  live.stop();
  live.online();
  expect(live.states).toEqual([false, true]);
  expect(live.sockets).toHaveLength(2);
  expect(live.timers.size).toBe(0);
});
