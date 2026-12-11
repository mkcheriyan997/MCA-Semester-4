import { useState, type ReactNode } from 'react'
import { Logo } from '../../components/Logo'
import { navigate } from '../../hooks/useHashRoute'
import { PLANNED_MODULES } from '../../lib/modules'
import type { SessionSummary } from '../../lib/types'
import { useSession } from '../../session'

interface NavItem {
  href: string
  label: string
  testId: string
}

/** Navigation is derived from the server's session summary. It is a convenience only:
 * every action is re-authorised server-side, and hidden links are not a control. */
export function navFor(s: SessionSummary): { section: string; items: NavItem[] }[] {
  const sections: { section: string; items: NavItem[] }[] = [
    {
      section: 'Workspace',
      items: [
        { href: '#/app', label: 'Overview', testId: 'nav-overview' },
        { href: '#/app/studies', label: 'My studies', testId: 'nav-studies' },
        { href: '#/app/profile', label: 'Profile & security', testId: 'nav-profile' },
      ],
    },
  ]
  const allPerms = new Set([...s.platform.permissions, ...s.institutions.flatMap((i) => i.permissions)])
  if (allPerms.has('kb.source.read')) {
    const kb: NavItem[] = [{ href: '#/app/kb', label: 'Search', testId: 'nav-kb-search' }]
    kb.push({ href: '#/app/kb/sources', label: 'Sources', testId: 'nav-kb-sources' })
    if (allPerms.has('kb.requirement.read'))
      kb.push({ href: '#/app/kb/requirements', label: 'Requirement baseline', testId: 'nav-kb-requirements' })
    if (allPerms.has('kb.global.manage') || allPerms.has('kb.institution.manage'))
      kb.push({ href: '#/app/kb/jobs', label: 'Ingestion', testId: 'nav-kb-jobs' })
    sections.push({ section: 'Knowledge base', items: kb })
  }
  for (const inst of s.institutions) {
    const p = new Set(inst.permissions)
    const items: NavItem[] = []
    const base = `#/app/i/${inst.id}`
    if (p.has('institution.user.read')) items.push({ href: `${base}/members`, label: 'People', testId: 'nav-members' })
    if (p.has('institution.role.assign') || p.has('institution.user.read'))
      items.push({ href: `${base}/roles`, label: 'Roles', testId: 'nav-roles' })
    if (p.has('institution.committee.read') || p.has('committee.member.read'))
      items.push({ href: `${base}/committees`, label: 'Committees & appointments', testId: 'nav-committees' })
    if (p.has('institution.audit.read')) items.push({ href: `${base}/audit`, label: 'Governance audit', testId: 'nav-audit' })
    if (items.length) sections.push({ section: inst.name ?? 'Institution', items })
  }
  const pp = new Set(s.platform.permissions)
  const platform: NavItem[] = []
  if (pp.has('platform.institution.manage'))
    platform.push({ href: '#/app/platform/institutions', label: 'Institutions', testId: 'nav-platform-institutions' })
  if (pp.has('platform.account.manage'))
    platform.push({ href: '#/app/platform/accounts', label: 'Accounts', testId: 'nav-platform-accounts' })
  if (pp.has('platform.security_log.read'))
    platform.push({ href: '#/app/platform/security', label: 'Security log', testId: 'nav-platform-security' })
  if (pp.has('platform.diagnostics.read'))
    platform.push({ href: '#/app/platform/diagnostics', label: 'Diagnostics', testId: 'nav-platform-diagnostics' })
  if (platform.length) sections.push({ section: 'Platform', items: platform })
  return sections
}

function Sidebar({ current, onNavigate }: { current: string; onNavigate?: () => void }) {
  const { summary, logout } = useSession()
  if (!summary) return null
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-5 p-4 text-sm">
      {navFor(summary).map((sec) => (
        <div key={sec.section}>
          <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{sec.section}</p>
          <ul className="space-y-1">
            {sec.items.map((it) => {
              const active = current === it.href.slice(1) || (it.href !== '#/app' && current.startsWith(it.href.slice(1)))
              return (
                <li key={it.href}>
                  <a
                    href={it.href}
                    data-testid={it.testId}
                    aria-current={active ? 'page' : undefined}
                    onClick={onNavigate}
                    className={`block rounded-md px-3 py-2 ${active ? 'bg-brand-50 font-medium text-brand-800' : 'text-slate-700 hover:bg-slate-50'}`}
                  >
                    {it.label}
                  </a>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
      <div>
        <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Planned modules</p>
        <ul className="space-y-1">
          {PLANNED_MODULES.map((m) => (
            <li key={m.key}>
              <span className="flex justify-between rounded-md px-3 py-1.5 text-slate-400" title={`Planned from ${m.checkpoint}`}>
                {m.label}
                <span className="text-[10px]">{m.checkpoint}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <button
        type="button"
        data-testid="sign-out"
        onClick={() => void logout().then(() => navigate('/login'))}
        className="mt-auto rounded-md px-3 py-2 text-left text-slate-600 hover:bg-slate-50"
      >
        Sign out
      </button>
    </nav>
  )
}

export function AppShell({ current, children }: { current: string; children: ReactNode }) {
  const { summary } = useSession()
  const [open, setOpen] = useState(false)
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="flex items-center justify-between px-4 py-3 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              className="rounded-md p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Toggle navigation"
              aria-expanded={open}
              onClick={() => setOpen((v) => !v)}
            >
              <svg viewBox="0 0 20 20" className="h-5 w-5" fill="currentColor" aria-hidden="true">
                <path d="M3 5h14v2H3zM3 9h14v2H3zM3 13h14v2H3z" />
              </svg>
            </button>
            <a href="#/app" aria-label="EthicLens workspace">
              <Logo className="text-ink-900" />
            </a>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <span className="hidden rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800 ring-1 ring-amber-600/20 sm:inline">
              Development · synthetic data only
            </span>
            <span className="text-slate-700" data-testid="signed-in-as">
              {summary?.user.full_name}
            </span>
          </div>
        </div>
      </header>
      <div className="flex">
        <aside className="hidden w-72 shrink-0 border-r border-slate-200 bg-white lg:block lg:min-h-[calc(100vh-61px)]">
          <Sidebar current={current} />
        </aside>
        {open && (
          <aside data-testid="mobile-nav" className="fixed inset-x-0 top-[61px] z-10 max-h-[80vh] overflow-y-auto border-b border-slate-200 bg-white shadow-lg lg:hidden">
            <Sidebar current={current} onNavigate={() => setOpen(false)} />
          </aside>
        )}
        <main className="min-w-0 flex-1 px-4 py-8 lg:px-10">{children}</main>
      </div>
    </div>
  )
}
