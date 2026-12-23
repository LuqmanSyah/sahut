export function storage(origin: string, access = () => window.localStorage) {
  const prefix = `sahut:${origin}:`;
  const memory = new Map<string, string>();
  let fallback = false;
  function get(name: string) {
    const key = prefix + name;
    if (!fallback) {
      try {
        const value = access().getItem(key);
        if (value !== null) memory.set(key, value);
        else memory.delete(key);
      } catch {
        fallback = true;
      }
    }
    return memory.get(key);
  }
  function set(name: string, value?: string) {
    const key = prefix + name;
    if (value === undefined) memory.delete(key);
    else memory.set(key, value);
    if (!fallback) {
      try {
        if (value === undefined) access().removeItem(key);
        else access().setItem(key, value);
      } catch {
        fallback = true;
      }
    }
  }
  return {
    token: () => get("token"),
    lastRead: () => {
      const n = Number(get("last_read_seq"));
      return Number.isSafeInteger(n) && n > 0 ? n : 0;
    },
    saveToken: (token: string) => set("token", token),
    read: (seq: number) => set("last_read_seq", String(seq)),
    clear: () => {
      set("token");
      set("last_read_seq");
    },
  };
}
