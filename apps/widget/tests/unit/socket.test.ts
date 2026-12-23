import { expect, test } from "bun:test";
import { connect } from "../../src/socket";

test("jeda sambung ulang, polling, autentikasi dan pembersihan", () => {
  const timers = new Map<number, () => void>();
  let online: (() => void) | undefined;
  let poll: (() => void) | undefined;
  let polls = 0,
    unauthorized = 0,
    attempts = 0;
  const clock = {
    setTimeout(task: () => void, ms: number) {
      timers.set(ms, task);
      return ms;
    },
    clearTimeout(id?: number) {
      if (id) timers.delete(id);
    },
    setInterval(task: () => void, ms: number) {
      expect(ms).toBe(10000);
      poll = task;
      return 1;
    },
    clearInterval(id?: number) {
      if (id) poll = undefined;
    },
    addEventListener(_: string, task: () => void) {
      online = task;
    },
    removeEventListener() {
      online = undefined;
    },
  };
  let close: (e: { code: number }) => void = () => {};
  let receive: (e: { data: string }) => void = () => {};
  let open: () => void = () => {};
  let sent = "";
  const connection = connect(
    "https://contoh.invalid",
    "rahasia",
    {
      onEvent() {},
      onDisconnect() {},
      onUnauthorized() {
        unauthorized++;
      },
      poll() {
        polls++;
      },
    },
    clock,
    (url) => {
      expect(url).toBe("wss://contoh.invalid/ws/widget");
      attempts++;
      return {
        set onclose(handler: ((e: { code: number }) => void) | null) {
          if (handler) close = handler;
        },
        set onmessage(handler: ((e: { data: string }) => void) | null) {
          if (handler) receive = handler;
        },
        set onopen(handler: (() => void) | null) {
          if (handler) open = handler;
        },
        send(data) {
          sent = String(data);
        },
        close() {},
      };
    },
    () => 0,
  );
  open();
  expect(JSON.parse(sent)).toEqual({ type: "auth", token: "rahasia" });
  for (const delay of [1, 2, 4, 8, 16, 30, 30]) {
    close({ code: 1006 });
    expect([...timers.keys()]).toEqual([delay * 1000]);
    expect(!!poll).toBe(attempts >= 3);
    timers.get(delay * 1000)?.();
  }
  poll?.();
  expect(polls).toBe(1);
  receive({
    data: JSON.stringify({
      type: "auth.ok",
      conversation_id: "x",
      data: { status: "ai_active", last_seq: 1 },
    }),
  });
  expect(poll).toBeUndefined();
  close({ code: 4401 });
  expect(unauthorized).toBe(1);
  expect(timers.has(1000)).toBe(true);
  online?.();
  expect(attempts).toBe(9);
  connection.close();
  expect(timers.size).toBe(0);
  expect(online).toBeUndefined();
});
