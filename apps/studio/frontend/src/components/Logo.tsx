export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="logo-mark">
        <svg viewBox="0 0 64 64" className="h-[22px] w-[22px]" aria-hidden="true">
          <ellipse
            cx="32"
            cy="19"
            rx="16.5"
            ry="6.5"
            fill="none"
            stroke="#fff"
            strokeWidth="4.2"
          />
          <path
            d="M15.5 19v23c0 3.9 7.4 7 16.5 7s16.5-3.1 16.5-7V19"
            fill="none"
            stroke="#fff"
            strokeWidth="4.2"
          />
          <path
            d="M15.5 30.5c0 3.9 7.4 7 16.5 7s16.5-3.1 16.5-7"
            fill="none"
            stroke="#fff"
            strokeWidth="4.2"
            opacity="0.86"
          />
          <circle cx="49.5" cy="48" r="6" fill="#2dd4bf" stroke="#fff" strokeWidth="2.4" />
        </svg>
      </div>
      {!compact ? (
        <div className="leading-tight">
          <div className="flex items-center gap-1.5 text-[14.5px] font-bold tracking-tight">
            OracleDock <span className="text-[var(--accent)]">Studio</span>
          </div>
          <div className="faint text-[9.5px] font-medium">Operator console</div>
        </div>
      ) : null}
    </div>
  );
}
