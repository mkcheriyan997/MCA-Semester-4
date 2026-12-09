import { useState } from 'react'
import { Logo } from '../components/Logo'
import { SystemStatusPanel } from '../components/SystemStatusPanel'
import type { SystemStatus } from '../hooks/useSystemStatus'
import { PLANNED_MODULES } from '../lib/modules'

function Sidebar({ onNavigate, label = 'Main' }: { onNavigate?: () => void; label?: string }) {
  return (
    <nav aria-label={label} className="flex h-full flex-col gap-6 p-4 text-sm">
      <div>
        <a
          href="#/dashboard"
          aria-current="page"
          onClick={onNavigate}
          className="flex items-center rounded-md bg-brand-50 px-3 py-2 font-medium text-brand-800"
        >
          Overview &amp; system status
        </a>
        <a
          href="#/login"
          onClick={onNavigate}
          data-testid="nav-sign-in"
          className="mt-1 flex items-center rounded-md px-3 py-2 text-slate-700 hover:bg-slate-50"
        >
          Sign in to your workspace
        </a>
      </div>
      <div>
        <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Planned modules</p>
        <ul className="space-y-1">
          {PLANNED_MODULES.map((m) => (
            <li key={m.key}>
              <button
                type="button"
                disabled
                aria-disabled="true"
                title={`Not available yet - planned from checkpoint ${m.checkpoint}`}
                data-testid={`nav-${m.key}`}
                className="flex w-full cursor-not-allowed items-center justify-between rounded-md px-3 py-2 text-left text-slate-400"
              >
                <span>{m.label}</span>
                <span className="shrink-0 whitespace-nowrap rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
                  Planned · {m.checkpoint}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <a href="#/" onClick={onNavigate} className="mt-auto px-3 text-slate-500 hover:text-slate-800">
        ← Back to home
      </a>
    </nav>
  )
}

export function Dashboard({ status }: { status: SystemStatus }) {
  const [menuOpen, setMenuOpen] = useState(false)
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="flex items-center justify-between px-4 py-3 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              className="rounded-md p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Toggle navigation"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((v) => !v)}
            >
              <svg viewBox="0 0 20 20" className="h-5 w-5" fill="currentColor" aria-hidden="true">
                <path d="M3 5h14v2H3zM3 9h14v2H3zM3 13h14v2H3z" />
              </svg>
            </button>
            <a href="#/" aria-label="EthicLens home">
              <Logo className="text-ink-900" />
            </a>
          </div>
          <span className="rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800 ring-1 ring-amber-600/20">
            Development · synthetic data only
          </span>
        </div>
      </header>

      <div className="flex">
        <aside className="hidden w-72 shrink-0 border-r border-slate-200 bg-white lg:block lg:min-h-[calc(100vh-61px)]">
          <Sidebar />
        </aside>
        {menuOpen && (
          <aside
            data-testid="mobile-nav"
            className="fixed inset-x-0 top-[61px] z-10 border-b border-slate-200 bg-white shadow-lg lg:hidden"
          >
            <Sidebar label="Main (mobile)" onNavigate={() => setMenuOpen(false)} />
          </aside>
        )}

        <main className="min-w-0 flex-1 px-4 py-8 lg:px-10">
          <h1 className="text-2xl font-bold tracking-tight text-ink-900">Overview</h1>
          <p className="mt-1 text-sm text-slate-600">
            Live status of EthicLens components. Functional modules are introduced at later checkpoints and are
            shown in the navigation as planned, not available.
          </p>
          <div className="mt-6">
            <SystemStatusPanel status={status} />
          </div>
        </main>
      </div>
    </div>
  )
}
