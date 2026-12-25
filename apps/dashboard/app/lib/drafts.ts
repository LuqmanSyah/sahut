// Tulisan yang belum terkirim disimpan per tab, sehingga tidak hilang saat sesi
// habis, halaman dimuat ulang, atau pengiriman gagal.
const PREFIX = "sahut:tulisan:";

function store() {
  try {
    return window.sessionStorage;
  } catch {
    return undefined;
  }
}

export const drafts = {
  read: (key: string) => store()?.getItem(PREFIX + key) ?? null,
  write(key: string, value: string) {
    try {
      if (value) store()?.setItem(PREFIX + key, value);
      else store()?.removeItem(PREFIX + key);
    } catch {
      // Penyimpanan penuh atau diblokir. Tulisan tetap ada di kolomnya.
    }
  },
  clear() {
    const storage = store();
    for (const key of Object.keys(storage ?? {}))
      if (key.startsWith(PREFIX)) storage?.removeItem(key);
  },
};
