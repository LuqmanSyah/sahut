import { afterEach, expect, test } from "bun:test";
import { drafts } from "../../app/lib/drafts";

const original = Object.getOwnPropertyDescriptor(globalThis, "window");
afterEach(() => {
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

test("akses penyimpanan ditolak atau penyimpanan penuh tidak mengganggu penulisan", () => {
  install({
    get sessionStorage() {
      throw new Error("Diblokir");
    },
  });
  drafts.write("a", "Halo");
  expect(drafts.read("a")).toBeNull();
  drafts.clear();
  const storage = new StorageStub();
  storage.setItem = () => {
    throw new Error("Penuh");
  };
  install({ sessionStorage: storage });
  drafts.write("a", "Halo");
  expect(drafts.read("a")).toBeNull();
  drafts.clear();
});
