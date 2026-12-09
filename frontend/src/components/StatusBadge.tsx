type Tone = 'ok' | 'warn' | 'error' | 'neutral'

const TONES: Record<Tone, string> = {
  ok: 'bg-emerald-50 text-emerald-800 ring-emerald-600/20',
  warn: 'bg-amber-50 text-amber-800 ring-amber-600/20',
  error: 'bg-rose-50 text-rose-800 ring-rose-600/20',
  neutral: 'bg-slate-100 text-slate-700 ring-slate-500/20',
}
const DOTS: Record<Tone, string> = {
  ok: 'bg-emerald-500',
  warn: 'bg-amber-500',
  error: 'bg-rose-500',
  neutral: 'bg-slate-400',
}

export function toneFor(status: string | null | undefined): Tone {
  switch (status) {
    case 'ok':
    case 'ready':
    case 'alive':
      return 'ok'
    case 'degraded':
    case 'disabled':
    case 'misconfigured':
      return 'warn'
    case 'error':
    case 'unavailable':
    case 'not_ready':
      return 'error'
    default:
      return 'neutral'
  }
}

export function StatusBadge({ status, label }: { status: string | null | undefined; label?: string }) {
  const tone = toneFor(status)
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${DOTS[tone]}`} aria-hidden="true" />
      {label ?? status ?? 'unknown'}
    </span>
  )
}
