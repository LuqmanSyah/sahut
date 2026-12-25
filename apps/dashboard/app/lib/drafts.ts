// Tulisan yang belum terkirim disimpan per tab, sehingga tidak hilang saat sesi
// habis, halaman dimuat ulang, atau pengiriman gagal.
const PREFIX = "sahut:tulisan:";
const OWNER = "pemilik";
// Pengganti jika penyimpanan browser penuh atau diblokir.
const memory = new Map<string, string>();

function store() {
  try {
    return window.sessionStorage;
  } catch {
    return undefined;
  }
}

export const drafts = {
  read: (key: string) =>
    memory.get(key) ?? store()?.getItem(PREFIX + key) ?? null,
  write(key: string, value: string) {
    if (value) memory.set(key, value);
    else memory.delete(key);
    try {
      if (value) store()?.setItem(PREFIX + key, value);
      else store()?.removeItem(PREFIX + key);
    } catch {
      // Tulisannya masih ada di memori selama tab ini terbuka.
    }
  },
  /** Tulisan admin lain dibuang, misalnya jika sesinya habis lalu admin berganti. */
  own(admin: string) {
    const before = drafts.read(OWNER);
    if (before && before !== admin) drafts.clear();
    drafts.write(OWNER, admin);
  },
  clear() {
    memory.clear();
    const storage = store();
    for (const key of Object.keys(storage ?? {}))
      if (key.startsWith(PREFIX)) storage?.removeItem(key);
  },
};

const UUID_LENGTH = 36;
const attempt = (id: string) => `${id}:kirim`;

/**
 * ID untuk satu balasan. Isi yang sama memakai ID yang sama sampai terkirim, juga
 * setelah halaman dimuat ulang, agar pelanggan tidak menerimanya dua kali.
 */
export function replyId(id: string, body: string) {
  const last = drafts.read(attempt(id));
  if (last?.slice(UUID_LENGTH) === body) return last.slice(0, UUID_LENGTH);
  const messageId = crypto.randomUUID();
  drafts.write(attempt(id), messageId + body);
  return messageId;
}

/** Balasan sudah terkirim atau tidak dibutuhkan lagi. */
export function discardReply(id: string) {
  drafts.write(id, "");
  drafts.write(attempt(id), "");
}
