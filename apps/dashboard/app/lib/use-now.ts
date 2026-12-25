import { useEffect, useState } from "react";

/** Waktu sekarang yang diperbarui berkala, untuk lama menunggu. */
export function useNow(every = 15_000) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(timer);
  }, [every]);
  return now;
}
