import { cn } from "~/lib/utils";

/** Matahari setengah terbenam, sama dengan tanda di halaman toko. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 48 40"
      aria-hidden="true"
      className={cn("shrink-0", className)}
    >
      <path fill="currentColor" d="M6 24a18 18 0 0 1 36 0Z" />
      <path
        stroke="currentColor"
        strokeWidth="3"
        fill="none"
        d="M1 29h46M10 35h28"
      />
    </svg>
  );
}
