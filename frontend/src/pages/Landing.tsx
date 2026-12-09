import { Logo } from '../components/Logo'
import { StatusBadge } from '../components/StatusBadge'
import type { SystemStatus } from '../hooks/useSystemStatus'

const PRINCIPLES = [
  {
    title: 'Committees decide',
    body: 'AI output is advisory. Approval and every ethical decision remain with the human ethics committee.',
  },
  {
    title: 'Evidence you can check',
    body: 'Planned assessments link each finding to the submission text and guideline provision it relies on.',
  },
  {
    title: 'Local-first AI',
    body: 'Inference runs on a local model on this machine. Submissions are not sent to external AI services.',
  },
]

export function Landing({ status }: { status: SystemStatus }) {
  const r = status.readiness
  const summary = status.error ? 'unavailable' : r?.status ?? 'checking'
  return (
    <div className="min-h-screen bg-white">
      <header className="border-b border-slate-200">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Logo className="text-ink-900" />
          <nav className="flex items-center gap-3">
            <span className="hidden rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800 ring-1 ring-amber-600/20 sm:inline">
              Development build · F2 access foundation
            </span>
            <a href="#/dashboard" className="rounded-md px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">
              System status
            </a>
            <a href="#/login" data-testid="header-sign-in" className="rounded-md bg-brand-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-brand-800">
              Sign in
            </a>
          </nav>
        </div>
      </header>

      <main>
        <section className="bg-gradient-to-b from-brand-50 to-white">
          <div className="mx-auto max-w-6xl px-6 py-16 sm:py-24">
            <p className="text-sm font-semibold uppercase tracking-wider text-brand-700">
              Research ethics evaluation &amp; institutional governance
            </p>
            <h1 className="mt-3 max-w-3xl text-4xl font-bold tracking-tight text-ink-900 sm:text-5xl">
              Research ethics review, supported by evidence you can verify.
            </h1>
            <p className="mt-5 max-w-2xl text-lg leading-8 text-slate-600">
              EthicLens is being built to help institutional ethics committees handle submissions consistently:
              structured intake, evidence-linked AI assistance and transparent, human-led decisions.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-4">
              <a href="#/login" className="rounded-md bg-brand-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-brand-800">
                Sign in
              </a>
              <a href="#/dashboard" className="rounded-md border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 shadow-sm hover:bg-slate-50">
                System status
              </a>
              <span className="inline-flex items-center gap-2 text-sm text-slate-600" data-testid="landing-status">
                System status <StatusBadge status={status.error ? 'error' : r?.status} label={summary} />
              </span>
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 py-14">
          <h2 className="text-xl font-semibold text-ink-900">Design principles</h2>
          <div className="mt-6 grid gap-6 md:grid-cols-3">
            {PRINCIPLES.map((p) => (
              <div key={p.title} className="rounded-xl border border-slate-200 p-6 shadow-sm">
                <h3 className="font-semibold text-slate-900">{p.title}</h3>
                <p className="mt-2 text-sm leading-6 text-slate-600">{p.body}</p>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-slate-50">
        <div className="mx-auto max-w-6xl px-6 py-6 text-xs leading-5 text-slate-500">
          Development foundation only. Synthetic data only. Not production-ready, and no claim of regulatory
          compliance or institutional approval is made.
        </div>
      </footer>
    </div>
  )
}
