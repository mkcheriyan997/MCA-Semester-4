import type { SystemStatus } from '../hooks/useSystemStatus'
import { StatusBadge, toneFor } from './StatusBadge'

const OVERALL_TEXT: Record<string, { title: string; body: string }> = {
  ready: { title: 'All systems ready', body: 'Application, database and local AI are available.' },
  degraded: {
    title: 'Running with reduced capability',
    body: 'AI assistance is currently unavailable. Manual workflows remain available.',
  },
  not_ready: {
    title: 'Not ready',
    body: 'The database is unavailable. The application cannot serve workflows until it recovers.',
  },
}

const BANNER: Record<string, string> = {
  ok: 'border-emerald-200 bg-emerald-50',
  warn: 'border-amber-200 bg-amber-50',
  error: 'border-rose-200 bg-rose-50',
  neutral: 'border-slate-200 bg-white',
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-1.5 text-sm">
      <dt className="text-slate-500">{k}</dt>
      <dd className="text-right font-medium text-slate-800">{v ?? '—'}</dd>
    </div>
  )
}

function Card({ title, status, children }: { title: string; status: string; children: React.ReactNode }) {
  return (
    <section
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
      aria-label={`${title} status`}
      data-testid={`component-${title.toLowerCase().replace(/\s+/g, '-')}`}
    >
      <div className="mb-3 flex items-center justify-between">
        <h3 className="font-semibold text-slate-900">{title}</h3>
        <StatusBadge status={status} />
      </div>
      <dl className="divide-y divide-slate-100">{children}</dl>
    </section>
  )
}

export function SystemStatusPanel({ status }: { status: SystemStatus }) {
  const { readiness, liveness, error, loading, checkedAt, refresh } = status

  const header = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-xs text-slate-500" aria-live="polite">
        {loading ? 'Checking…' : checkedAt ? `Last checked ${checkedAt.toLocaleTimeString()}` : ''}
      </p>
      <button
        type="button"
        onClick={refresh}
        disabled={loading}
        className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-50"
      >
        Refresh
      </button>
    </div>
  )

  if (error) {
    return (
      <div className="space-y-4">
        {header}
        <div role="alert" className={`rounded-xl border p-5 ${BANNER.error}`} data-testid="overall-status">
          <p className="font-semibold text-rose-900">Backend unreachable</p>
          <p className="mt-1 text-sm text-rose-800">
            {error}. Component status cannot be determined. Start the stack with <code>scripts/start.sh</code>.
          </p>
        </div>
      </div>
    )
  }

  if (!readiness) {
    return (
      <div className="space-y-4">
        {header}
        <div className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-500" data-testid="overall-status">
          Checking system status…
        </div>
      </div>
    )
  }

  const overall = OVERALL_TEXT[readiness.status]
  const { database: db, ai } = readiness.components
  return (
    <div className="space-y-4">
      {header}
      <div
        role="status"
        className={`rounded-xl border p-5 ${BANNER[toneFor(readiness.status)]}`}
        data-testid="overall-status"
        data-status={readiness.status}
      >
        <div className="flex flex-wrap items-center gap-3">
          <p className="font-semibold">{overall.title}</p>
          <StatusBadge status={readiness.status} />
        </div>
        <p className="mt-1 text-sm text-slate-700">{overall.body}</p>
        <div className="mt-3 flex flex-wrap gap-2 text-xs">
          <StatusBadge
            status={readiness.capabilities.manual_workflow ? 'ok' : 'error'}
            label={`Manual workflow ${readiness.capabilities.manual_workflow ? 'available' : 'unavailable'}`}
          />
          <StatusBadge
            status={readiness.capabilities.ai_assistance ? 'ok' : 'degraded'}
            label={`AI assistance ${readiness.capabilities.ai_assistance ? 'available' : 'unavailable'}`}
          />
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <Card title="Application" status={liveness?.status === 'alive' ? 'ok' : 'error'}>
          <Row k="API" v={liveness ? 'responding' : 'no response'} />
          <Row k="Version" v={readiness.version} />
          <Row k="Environment" v={readiness.environment} />
        </Card>
        <Card title="Database" status={db.status}>
          <Row k="PostgreSQL" v={db.server_version} />
          <Row k="pgvector" v={db.pgvector_version} />
          <Row k="Vector query" v={db.vector_query_ok ? 'passed' : 'failed'} />
          {db.detail && <Row k="Detail" v={db.detail} />}
        </Card>
        <Card title="Local AI" status={ai.status}>
          <Row k="Provider" v={ai.provider} />
          <Row k="Model" v={ai.model} />
          <Row k="Model installed" v={ai.model_available ? 'yes' : 'no'} />
          <Row k="Server" v={ai.server_version} />
          {ai.detail && <Row k="Detail" v={ai.detail} />}
        </Card>
      </div>
    </div>
  )
}
