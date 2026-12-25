import { expect, test } from "bun:test";
import { duration, handoffLabel } from "../../app/lib/format";

test("lama menunggu dibulatkan ke bawah pada batas menit, jam, dan hari", () => {
  const minute = 60_000;
  const hour = 60 * minute;
  expect(duration(0)).toBe("Baru saja");
  expect(duration(59_000)).toBe("Baru saja");
  expect(duration(minute)).toBe("1 menit");
  expect(duration(59 * minute)).toBe("59 menit");
  expect(duration(60 * minute)).toBe("1 jam");
  expect(duration(125 * minute)).toBe("2 jam 5 menit");
  expect(duration(23 * hour + 59 * minute)).toBe("23 jam 59 menit");
  expect(duration(24 * hour)).toBe("1 hari");
  expect(duration(49 * hour)).toBe("2 hari 1 jam");
});

test("label membedakan empat keadaan pengalihan", () => {
  expect(handoffLabel({ status: "waiting_admin", needs_reply: true })).toBe(
    "Menunggu",
  );
  expect(handoffLabel({ status: "admin_active", needs_reply: true })).toBe(
    "Perlu dibalas",
  );
  expect(handoffLabel({ status: "admin_active", needs_reply: false })).toBe(
    "Ditangani",
  );
  expect(handoffLabel({ status: "resolved", needs_reply: false })).toBe(
    "Selesai",
  );
});
