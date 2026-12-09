import { Badge, Card, PageHeader, fmtDate } from '../../components/ui'
import { roleLabel } from '../../lib/types'
import { useSession } from '../../session'

export function Overview() {
  const { summary } = useSession()
  if (!summary) return null
  const mfa = summary.mfa
  return (
    <>
      <PageHeader title={`Welcome, ${summary.user.full_name}`} subtitle="Your access in EthicLens, as currently granted by the server." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Your roles">
          {summary.platform.roles.length === 0 && summary.institutions.every((i) => i.roles.length === 0) ? (
            <p className="text-sm text-slate-600" data-testid="no-roles">
              You have no roles yet. An institution administrator can add you to an institution; EC roles come from
              recorded appointments.
            </p>
          ) : (
            <ul className="space-y-3 text-sm" data-testid="role-list">
              {summary.platform.roles.map((r) => (
                <li key={r}>
                  <Badge>Platform</Badge> {roleLabel(r)}
                </li>
              ))}
              {summary.institutions.map((i) => (
                <li key={i.id}>
                  <p className="font-medium">
                    {i.name} {i.is_synthetic && <Badge tone="warn">synthetic</Badge>}
                  </p>
                  <p className="text-slate-600">{i.roles.length ? i.roles.map(roleLabel).join(', ') : 'Member (no roles)'}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Security">
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">Two-step verification</dt>
              <dd>
                {mfa.enrolled ? <Badge tone="ok">enabled</Badge> : <Badge>not enrolled</Badge>}{' '}
                {mfa.state === 'verified' && <Badge tone="ok">verified this session</Badge>}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Session ends (inactivity)</dt>
              <dd>{fmtDate(summary.session.idle_expires_at)}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Session ends (latest)</dt>
              <dd>{fmtDate(summary.session.absolute_expires_at)}</dd>
            </div>
          </dl>
        </Card>
      </div>
      <p className="mt-6 text-xs text-slate-500">
        EthicLens is a development build. It records governance actions and access decisions; it does not make ethical
        approval decisions.
      </p>
    </>
  )
}
