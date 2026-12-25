import { afterEach, expect, test } from "bun:test";
import { discardReply, drafts, replyId } from "../../app/lib/drafts";

const original = Object.getOwnPropertyDescriptor(globalThis, "window");
afterEach(() => {
  drafts.clear();
  if (original) Object.defineProperty(globalThis, "window", original);
  else Reflect.deleteProperty(globalThis, "window");
});

function install(value: object) {
  Object.defineProperty(globalThis, "window", { value, configurable: true });
}

class StorageStub {
  [key: string]: unknown;
  getItem(key: string) {
    return this[key] ?? null;
  }
  setItem(key: string, value: string) {
    this[key] = value;
  }
  removeItem(key: string) {
    Reflect.deleteProperty(this, key);
  }
}

test("tulisan disimpan per percakapan dan teks kosong menghapusnya", () => {
  install({ sessionStorage: new StorageStub() });
  drafts.write("a", "Halo");
  expect(drafts.read("a")).toBe("Halo");
  expect(drafts.read("b")).toBeNull();
  drafts.write("a", "");
  expect(drafts.read("a")).toBeNull();
});

test("clear hanya menghapus tulisan Sahut", () => {
  const storage = new StorageStub();
  install({ sessionStorage: storage });
  storage.setItem("tema", "gelap");
  drafts.write("a", "Halo");
  drafts.write("b", "Selamat pagi");
  drafts.clear();
  expect(Object.keys(storage)).toEqual(["tema"]);
  expect(storage.getItem("tema")).toBe("gelap");
});

test("tulisan bertahan untuk admin yang sama dan dibuang jika adminnya berganti", () => {
  install({ sessionStorage: new StorageStub() });
  drafts.write("a", "Halo");
  // Pemiliknya belum tercatat, misalnya di tab yang baru dibuka.
  for (const admin of ["raka", "raka"]) {
    drafts.own(admin);
    expect(drafts.read("a")).toBe("Halo");
  }
  drafts.own("sinta");
  expect(drafts.read("a")).toBeNull();
});

test("tulisan tetap diingat saat penyimpanan ditolak atau penuh", () => {
  const full = new StorageStub();
  full.setItem = () => {
    throw new Error("Penuh");
  };
  for (const browser of [
    {
      get sessionStorage() {
        throw new Error("Diblokir");
      },
    },
    { sessionStorage: full },
  ]) {
    install(browser);
    drafts.write("a", "Halo");
    expect(drafts.read("a")).toBe("Halo");
    drafts.clear();
    expect(drafts.read("a")).toBeNull();
  }
});

test("isi yang sama memakai ID yang sama sampai terkirim, juga setelah dimuat ulang", async () => {
  install({ sessionStorage: new StorageStub() });
  const first = replyId("a", "Halo");
  expect(replyId("a", "Halo")).toBe(first);
  expect(replyId("b", "Halo")).not.toBe(first);
  // Modul yang baru dimuat hanya punya isi sessionStorage, seperti halaman baru.
  const reloaded = `../../app/lib/drafts?${crypto.randomUUID()}`;
  const page: typeof import("../../app/lib/drafts") = await import(reloaded);
  expect(page.replyId("a", "Halo")).toBe(first);
  expect(replyId("a", "Halo, Kak")).not.toBe(first);
  const last = replyId("a", "Halo");
  discardReply("a");
  expect(replyId("a", "Halo")).not.toBe(last);
});
