import { expect, spyOn, test } from "bun:test";
import {
  isConfig,
  isConversation,
  isCreated,
  isMessage,
  NetworkError,
  widgetApi,
} from "../../src/api";
import { isEvent } from "../../src/socket";
import { storage } from "../../src/storage";

test("validasi data luar dan event", () => {
  const message = {
    sender: "customer",
    seq: 1,
    id: "m",
    body: "Halo",
    sources: [],
    created_at: "2026-12-23T10:00:00Z",
  };
  const base = {
    status: "ai_active",
    conversation_id: "c",
    business_hours: { label: "Senin", is_open: false },
  };
  expect(isMessage(message)).toBe(true);
  for (const invalid of [
    null,
    {},
    { ...message, sources: [0] },
    { ...message, created_at: "x" },
    { ...message, seq: 1.2 },
    { ...message, sender: "bot" },
  ])
    expect(isMessage(invalid)).toBe(false);
  expect(isCreated({ ...base, message, token: "t" })).toBe(true);
  expect(isCreated({ ...base, message })).toBe(false);
  expect(isConversation({ ...base, messages: [message] })).toBe(true);
  expect(isConversation({ ...base, messages: [null] })).toBe(false);
  expect(
    isConfig({
      ...base,
      example_questions: [1, 2, 3],
      message_max_chars: 500,
      greeting: "",
      notice: "",
    }),
  ).toBe(false);
  expect(isEvent({ ...base, type: "message.created", data: message })).toBe(
    true,
  );
  expect(isEvent({ ...base, type: "ai.typing", data: { is_typing: 1 } })).toBe(
    false,
  );
  expect(isEvent({ ...base, type: "asing", data: message })).toBe(false);
});
test("penyimpanan tetap berfungsi saat akses ditolak", () => {
  const store = storage("https://contoh.invalid", () => {
    throw Error();
  });
  store.saveToken("abc");
  store.read(12);
  expect(store.token()).toBe("abc");
  expect(store.lastRead()).toBe(12);
  store.clear();
  expect(store.token()).toBeUndefined();
  expect(store.lastRead()).toBe(0);
});
test("respons yang salah bentuk menjadi NetworkError", async () => {
  await expect(
    widgetApi("data:application/json,{}").getConfig(),
  ).rejects.toBeInstanceOf(NetworkError);
});

test("429 mengutamakan body, lalu header, lalu 60 detik", async () => {
  const fetchMock = spyOn(globalThis, "fetch");
  try {
    for (const [body, header, expected] of [
      [5, 10, 5],
      [undefined, 10, 10],
      [undefined, undefined, 60],
    ]) {
      fetchMock.mockResolvedValueOnce(
        Response.json(
          {
            error: {
              code: "rate_limited",
              message: "Tunggu.",
              retry_after: body,
            },
          },
          {
            status: 429,
            headers: header ? { "Retry-After": String(header) } : {},
          },
        ),
      );
      await expect(
        widgetApi("https://contoh.invalid").getConversation("token", 2),
      ).rejects.toMatchObject({
        status: 429,
        code: "rate_limited",
        retryAfter: expected,
      });
    }
    const [url, options] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe(
      "https://contoh.invalid/api/v1/widget/conversation?after_seq=2",
    );
    expect(options?.credentials).toBe("omit");
    expect(new Headers(options?.headers).get("Authorization")).toBe(
      "Bearer token",
    );
  } finally {
    fetchMock.mockRestore();
  }
});
