const CLOUD = "M17 42a13 13 0 0 1-2.2-25.8A18 18 0 0 1 49.5 14 14 14 0 0 1 48 42z";

export function Cloud({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 64 44" aria-hidden="true">
      <path d={CLOUD} fill="url(#cloud-fill)" />
    </svg>
  );
}

/** The mark and the name, as one piece. */
export function Lockup({ small = false }: { small?: boolean }) {
  return (
    <span className={small ? "lockup lockup-small" : "lockup"} role="img" aria-label="Freefall">
      <Cloud className="lockup-cloud" />
      <span className="lockup-word" aria-hidden="true">
        FREEFALL
      </span>
    </span>
  );
}
