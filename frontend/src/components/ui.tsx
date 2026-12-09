import { useState, type FormEvent, type ReactNode } from 'react'
import { ApiError } from '../lib/http'

export function Button({
  children,
  variant = 'primary',
  type = 'button',
  disabled,
  onClick,
  testId,
}: {
  children: ReactNode
  variant?: 'primary' | 'secondary' | 'danger' | 'link'
  type?: 'button' | 'submit'
  disabled?: boolean
  onClick?: () => void
  testId?: string
}) {
  const styles = {
    primary: 'bg-brand-700 text-white hover:bg-brand-800 shadow-sm',
    secondary: 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 shadow-sm',
    danger: 'border border-rose-300 bg-white text-rose-700 hover:bg-rose-50',
    link: 'text-brand-700 hover:underline px-0',
  }[variant]
  return (
    <button
      type={type}
      disabled={disabled}
      onClick={onClick}
      data-testid={testId}
      className={`rounded-md px-3 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}
    >
      {children}
    </button>
  )
}

export function Field({
  label,
  name,
  type = 'text',
  value,
  onChange,
  autoComplete,
  required = true,
  hint,
  inputMode,
  maxLength,
}: {
  label: string
  name: string
  type?: string
  value: string
  onChange: (v: string) => void
  autoComplete?: string
  required?: boolean
  hint?: string
  inputMode?: 'numeric' | 'text' | 'email'
  maxLength?: number
}) {
  const id = `f-${name}`
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-slate-700">
        {label}
      </label>
      <input
        id={id}
        name={name}
        type={type}
        value={value}
        required={required}
        autoComplete={autoComplete}
        inputMode={inputMode}
        maxLength={maxLength}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm shadow-sm focus:border-brand-600"
      />
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

export function Select({
  label,
  name,
  value,
  onChange,
  options,
  required = true,
}: {
  label: string
  name: string
  value: string
  onChange: (v: string) => void
  options: [string, string][]
  required?: boolean
}) {
  const id = `s-${name}`
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-slate-700">
        {label}
      </label>
      <select
        id={id}
        name={name}
        value={value}
        required={required}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm shadow-sm"
      >
        <option value="">Select…</option>
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </div>
  )
}

export function Alert({ tone = 'error', children, testId }: { tone?: 'error' | 'info' | 'success' | 'warn'; children: ReactNode; testId?: string }) {
  const styles = {
    error: 'border-rose-200 bg-rose-50 text-rose-900',
    info: 'border-sky-200 bg-sky-50 text-sky-900',
    success: 'border-emerald-200 bg-emerald-50 text-emerald-900',
    warn: 'border-amber-200 bg-amber-50 text-amber-900',
  }[tone]
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} data-testid={testId} className={`rounded-md border px-4 py-3 text-sm ${styles}`}>
      {children}
    </div>
  )
}

export function Card({ title, children, actions }: { title?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="font-semibold text-slate-900">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function PageHeader({ title, subtitle }: { title: string; subtitle?: ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-bold tracking-tight text-ink-900">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-slate-600">{subtitle}</p>}
    </div>
  )
}

export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'ok' | 'warn' | 'error' }) {
  const styles = {
    neutral: 'bg-slate-100 text-slate-700',
    ok: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
    warn: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20',
    error: 'bg-rose-50 text-rose-800 ring-1 ring-rose-600/20',
  }[tone]
  return <span className={`inline-flex rounded px-1.5 py-0.5 text-xs font-medium ${styles}`}>{children}</span>
}

export function Table({ headers, children, empty }: { headers: string[]; children: ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-200 text-sm">
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h} scope="col" className="px-3 py-2 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
      {empty && <p className="px-3 py-6 text-center text-sm text-slate-500">Nothing to show.</p>}
    </div>
  )
}

export function Td({ children }: { children: ReactNode }) {
  return <td className="px-3 py-2 align-top text-slate-800">{children}</td>
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <p className="text-sm text-slate-500" aria-live="polite">
      {label}
    </p>
  )
}

/** Renders an API error using the server's (already generic) message. */
export function ErrorState({ error }: { error: unknown }) {
  if (error instanceof ApiError) {
    if (error.status === 403) {
      return (
        <Alert testId="forbidden">
          <p className="font-semibold">Not permitted</p>
          <p>{error.message}</p>
        </Alert>
      )
    }
    if (error.status === 404) return <Alert testId="not-found">Not found, or not available to you.</Alert>
    if (error.status === 0 || error.status >= 500) {
      return (
        <Alert testId="service-error">
          <p className="font-semibold">Service problem</p>
          <p>{error.message}</p>
        </Alert>
      )
    }
    return <Alert>{error.message}</Alert>
  }
  return <Alert testId="service-error">Something went wrong. Try again.</Alert>
}

/** A form whose submit handler reports API errors inline. */
export function Form({
  onSubmit,
  children,
  submitLabel,
  testId,
}: {
  onSubmit: () => Promise<void>
  children: ReactNode
  submitLabel: string
  testId?: string
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const handle = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onSubmit()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form onSubmit={handle} className="space-y-4" data-testid={testId} noValidate={false}>
      {error !== null && <ErrorState error={error} />}
      {children}
      <Button type="submit" disabled={busy}>
        {busy ? 'Please wait…' : submitLabel}
      </Button>
    </form>
  )
}

export const fmtDate = (v: string | null | undefined) => (v ? new Date(v).toLocaleString() : '—')
export const fmtDay = (v: string | null | undefined) => v ?? '—'
