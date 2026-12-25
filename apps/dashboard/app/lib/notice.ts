import { useSyncExternalStore } from "react";

// Satu kabar singkat, misalnya "Percakapan ditandai selesai.". Disimpan di luar
// komponen agar tetap tampil setelah pindah halaman.
const VISIBLE = 8000;
let current = "";
let timer: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();

function set(text: string) {
  current = text;
  for (const listener of listeners) listener();
}

export function notify(text: string) {
  clearTimeout(timer);
  set(text);
  timer = setTimeout(() => set(""), VISIBLE);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export const useNotice = () =>
  useSyncExternalStore(
    subscribe,
    () => current,
    () => "",
  );
