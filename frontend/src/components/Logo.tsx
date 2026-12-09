export function Logo({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-semibold tracking-tight ${className}`}>
      <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden="true">
        <rect width="32" height="32" rx="8" className="fill-brand-700" />
        <circle cx="14" cy="14" r="7" fill="none" stroke="#fff" strokeWidth="2.5" />
        <path d="M19 19l6 6" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" />
        <path d="M11 14l2 2 4-4" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className="text-lg">EthicLens</span>
    </span>
  )
}
