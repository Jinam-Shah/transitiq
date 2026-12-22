/** The TransitIQ mark: four line colours converging on a station. */
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#1e1b4b" />
      <path d="M6 10h9" stroke="#DA291C" strokeWidth="3" strokeLinecap="round" />
      <path d="M6 16h9" stroke="#ED8B00" strokeWidth="3" strokeLinecap="round" />
      <path d="M6 22h9" stroke="#00843D" strokeWidth="3" strokeLinecap="round" />
      <circle cx="21" cy="16" r="6" fill="#fff" />
      <circle cx="21" cy="16" r="3" fill="#003DA5" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="inline-flex items-center gap-2 text-lg font-bold tracking-tight text-slate-900">
      <LogoMark />
      <span>
        Transit<span className="text-brand-600">IQ</span>
      </span>
    </span>
  );
}
