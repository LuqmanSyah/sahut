import { useId } from "react";
import { WORKDAY } from "~/lib/format";

/**
 * Matahari yang turun selama pelanggan menunggu dan tenggelam setelah satu hari
 * kerja. Hiasan saja: lama menunggu selalu tertulis di sebelahnya.
 */
export function Sun({ waited }: { waited: number | null }) {
  const clip = useId();
  const set = waited === null ? 1 : Math.min(1, Math.max(0, waited / WORKDAY));
  return (
    <svg viewBox="0 0 44 32" aria-hidden="true" className="w-11 shrink-0">
      <clipPath id={clip}>
        <path d="M0 0h44v25H0z" />
      </clipPath>
      {waited !== null && (
        <circle
          cx="22"
          cy={12 + set * 19}
          r="10"
          clipPath={`url(#${clip})`}
          fill={`color-mix(in oklab, var(--dusk) ${Math.round(set * 100)}%, var(--sunset))`}
        />
      )}
      <path
        stroke={waited === null ? "var(--border)" : "var(--night)"}
        strokeWidth="2"
        strokeLinecap="round"
        d="M3 27h38"
      />
    </svg>
  );
}
