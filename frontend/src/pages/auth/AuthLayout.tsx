import type { ReactNode } from 'react'
import { Logo } from '../../components/Logo'

export function AuthLayout({ title, children, footer }: { title: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center bg-slate-50 px-4 py-10">
      <a href="#/" aria-label="EthicLens home">
        <Logo className="text-ink-900" />
      </a>
      <p className="mt-2 rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800 ring-1 ring-amber-600/20">
        Development · synthetic data only
      </p>
      <main className="mt-6 w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="mb-4 text-xl font-semibold text-ink-900">{title}</h1>
        {children}
      </main>
      {footer && <div className="mt-4 text-sm text-slate-600">{footer}</div>}
    </div>
  )
}
