import { expect, test } from "bun:test";
import type { Message } from "../../src/api";
import {
  blocked,
  countdown,
  initial,
  lengthOf,
  merge,
  reduce,
  type State,
  tooLong,
  typing,
  unread,
} from "../../src/state";

const input = { body: "halo", client_message_id: "id" };
const customer: Message = {
  sender: "customer",
  seq: 1,
  body: "halo",
  id: "a",
  created_at: "2026-12-23T09:00:00Z",
  sources: [],
};
const reply: Message = {
  ...customer,
  sender: "ai",
  seq: 2,
  body: "Jawaban",
  sources: ["Katalog", "Harga"],
};
const start: State = { ...initial, phase: "ready" };
const sending = reduce(start, { type: "send", input, keepDraft: false });
const received = reduce(sending, {
  type: "receive",
  messages: [reply, customer, customer],
});
test("merge mengurutkan seq dan menjaga pesan pertama", () => {
  expect(merge([reply], [customer, { ...reply, body: "duplikat" }])).toEqual([
    customer,
    reply,
  ]);
  expect(received.messages).toEqual([reply]);
  expect(received.held).toEqual([customer]);
  expect(received.announcement).toBe(
    "Asisten AI: Jawaban Sumber: Katalog; Harga",
  );
  const sent = reduce(received, { type: "sent", message: customer });
  expect(sent.messages).toEqual([customer, reply]);
  expect(sent.pending).toBeUndefined();
});
const lost = { type: "reject", status: 0, message: "" } as const;
test("pesan yang tersimpan tidak ditandai gagal meski balasan POST hilang", () => {
  // Pesannya sudah datang lewat WebSocket sebelum POST gagal.
  const stored = reduce(received, lost);
  expect(stored.messages).toEqual([customer, reply]);
  expect(stored.failed).toEqual([]);
  expect(stored.error).toBe("");

  // Pesannya baru datang setelah koneksi tersambung lagi.
  const failed = reduce(sending, lost);
  expect(failed.failed).toEqual([input]);
  expect(failed.error).toBe("Gagal terkirim");
  const other = { ...customer, body: "dari tab lain" };
  expect(reduce(failed, { type: "receive", messages: [other] }).failed).toEqual(
    [input],
  );
  const synced = reduce(failed, {
    type: "receive",
    messages: [customer, reply],
  });
  expect(synced.messages).toEqual([customer, reply]);
  expect(synced.failed).toEqual([]);
  expect(synced.error).toBe("");
});
test("pesan lama yang isinya sama tidak menghapus tanda gagal", () => {
  const before: State = { ...start, messages: [customer, reply] };
  const again = { body: " halo ", client_message_id: "id-2" };
  const failed = reduce(
    reduce(before, { type: "send", input: again, keepDraft: false }),
    lost,
  );
  expect(failed.failed).toEqual([again]);
  const history = reduce(failed, {
    type: "receive",
    messages: [customer, reply],
  });
  expect(history.failed).toEqual([again]);
  const arrived = reduce(failed, {
    type: "receive",
    messages: [{ ...customer, seq: 3 }],
  });
  expect(arrived.failed).toEqual([]);
});
test("satu pesan yang datang hanya menghapus satu tanda gagal", () => {
  const again = { ...input, client_message_id: "id-2" };
  const once = reduce(sending, lost);
  const twice = reduce(
    reduce(once, { type: "send", input: again, keepDraft: false }),
    lost,
  );
  expect(twice.failed).toEqual([input, again]);
  const one = reduce(twice, { type: "receive", messages: [customer] });
  expect(one.failed).toEqual([again]);
  expect(one.error).toBe("Gagal terkirim");
  const both = reduce(one, {
    type: "receive",
    messages: [customer, { ...customer, seq: 2 }],
  });
  expect(both.failed).toEqual([]);
  expect(both.error).toBe("");

  // Kirim ulang satu pesan tidak menghapus tanda gagal pesan lain yang isinya sama.
  const resending = reduce(twice, { type: "send", input, keepDraft: true });
  const resent = reduce(resending, { type: "sent", message: customer });
  expect(resent.failed).toEqual([again]);
});
test("riwayat lama tidak diumumkan, hanya balasan baru yang dihitung", () => {
  const history = reduce(start, {
    type: "receive",
    history: true,
    messages: [customer, reply, { ...reply, seq: 3, sender: "system" }],
  });
  expect(history.announcement).toBe("");
  expect(unread(history)).toBe(2);
  expect(unread({ ...history, lastRead: 2 })).toBe(1);
});
test("indikator berasal dari POST, status dan pesan terakhir", () => {
  expect(typing(sending)).toBe(true);
  expect(typing({ ...sending, status: "resolved" })).toBe(true);
  expect(typing({ ...sending, status: "waiting_admin" })).toBe(false);
  const sent = reduce(sending, { type: "sent", message: customer });
  expect(typing(sent)).toBe(true);
  expect(blocked(reduce(sent, { type: "timeout" }))).toBe(false);
  expect(blocked({ ...sent, status: "admin_active" })).toBe(false);
  expect(typing({ ...sent, messages: [customer, reply] })).toBe(false);
});
for (const status of [401, 409, 422, 429]) {
  test(`penolakan ${status} mempertahankan tulisan baru`, () => {
    const state = reduce(
      { ...received, draft: "baru", lastRead: 2 },
      { type: "reject", status, message: "Tidak valid", seconds: 5 },
    );
    expect(state.draft).toBe("halo\nbaru");
    expect(state.pending).toBeUndefined();
    expect(state.remaining).toBe(status === 429 ? 5 : 0);
    if (status === 401) {
      expect(state.messages).toEqual([]);
      expect(state.lastRead).toBe(0);
    }
    if (status === 409) expect(state.error).toContain("masih memproses");
    if (status === 422) expect(state.error).toBe("Tidak valid");
    if (status === 429) {
      expect(blocked(state)).toBe(true);
      expect(reduce(state, { type: "tick", remaining: 1 }).error).toBe(
        state.error,
      );
      expect(blocked(reduce(state, { type: "tick", remaining: 0 }))).toBe(
        false,
      );
    }
  });
}
test("durasi dan titik kode", () => {
  expect(countdown(42)).toBe("42 detik");
  expect(countdown(725)).toBe("12 menit 5 detik");
  expect(countdown(11520)).toBe("3 jam 12 menit");
  expect(lengthOf("  𐐀a\n ")).toBe(2);
  expect(
    tooLong({
      ...initial,
      draft: "𐐀".repeat(520),
      config: {
        greeting: "",
        notice: "",
        business_hours: { label: "", is_open: true },
        example_questions: [],
        message_max_chars: 500,
      },
    }),
  ).toBe("Pesan terlalu panjang: 520 dari maksimal 500 karakter.");
});
