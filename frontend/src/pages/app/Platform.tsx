import { useState } from 'react'
import { Alert, Badge, Card, ErrorState, Field, Form, Loading, PageHeader, Select, Table, Td, fmtDate } from '../../components/ui'
import { useResource } from '../../hooks/useResource'
import { get, post } from '../../lib/http'
import type { Institution, SecurityEntry } from '../../lib/types'

export function Institutions() {
  const list = useResource(() => get<Institution[]>('/institutions'), [])
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [target, setTarget] = useState('')
  const [email, setEmail] = useState('')
  const [person, setPerson] = useState('')
  const [role, setRole] = useState('institution_admin')
  const [msg, setMsg] = useState<string | null>(null)
  return (
    <>
      <PageHeader title="Institutions" subtitle="Platform administration: institution records and their administrators. No access to committee or study records." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Register a synthetic institution">
          <Form
            submitLabel="Create institution"
            onSubmit={async () => {
              await post('/institutions', { code, name, is_synthetic: true })
              setCode('')
              setName('')
              list.reload()
            }}
          >
            <Field label="Code" name="inst-code" value={code} onChange={(v) => setCode(v.toUpperCase())} />
            <Field label="Name" name="inst-name" value={name} onChange={setName} />
          </Form>
        </Card>
        <Card title="Onboard an institution administrator or Head of Institution">
          {msg && (
            <div className="mb-3">
              <Alert tone="success">{msg}</Alert>
            </div>
          )}
          <Form
            submitLabel="Send invitation"
            onSubmit={async () => {
              await post(`/institutions/${target}/admins`, { email, full_name: person, role_key: role })
              setMsg(`Invitation sent to ${email}.`)
              setEmail('')
              setPerson('')
            }}
          >
            <Select label="Institution" name="onboard-inst" value={target} onChange={setTarget} options={(list.data ?? []).map((i) => [i.id, i.name])} />
            <Select
              label="Role"
              name="onboard-role"
              value={role}
              onChange={setRole}
              options={[
                ['institution_admin', 'Institution administrator'],
                ['head_of_institution', 'Head of Institution'],
              ]}
            />
            <Field label="Email" name="onboard-email" type="email" value={email} onChange={setEmail} />
            <Field label="Full name" name="onboard-name" value={person} onChange={setPerson} />
          </Form>
        </Card>
      </div>
      <div className="mt-4">
        <Card title="All institutions">
          {list.error ? (
            <ErrorState error={list.error} />
          ) : !list.data ? (
            <Loading />
          ) : (
            <Table headers={['Code', 'Name', 'Timezone', 'Status']} empty={list.data.length === 0}>
              {list.data.map((i) => (
                <tr key={i.id}>
                  <Td>{i.code}</Td>
                  <Td>
                    {i.name} {i.is_synthetic && <Badge tone="warn">synthetic</Badge>}
                  </Td>
                  <Td>{i.timezone}</Td>
                  <Td>{i.status}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  )
}

interface Account {
  id: string
  email: string
  full_name: string
  status: string
}

export function Accounts() {
  const [q, setQ] = useState('')
  const list = useResource(() => get<Account[]>(`/admin/users?q=${encodeURIComponent(q)}`), [q])
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<unknown>(null)
  const act = async (id: string, action: string) => {
    const reason = window.prompt(`Reason for ${action} (recorded in the audit trail)`)
    if (!reason) return
    setBusy(id)
    setErr(null)
    try {
      await post(`/admin/users/${id}/${action}`, { reason })
      list.reload()
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(null)
    }
  }
  return (
    <>
      <PageHeader title="Accounts" subtitle="Suspend, disable or reactivate accounts. Takes effect on the account's next request; sessions are revoked." />
      <Card>
        <div className="mb-4 max-w-sm">
          <Field label="Search" name="account-search" required={false} value={q} onChange={setQ} />
        </div>
        {err !== null && <ErrorState error={err} />}
        {list.error ? (
          <ErrorState error={list.error} />
        ) : !list.data ? (
          <Loading />
        ) : (
          <Table headers={['Name', 'Email', 'Status', '']} empty={list.data.length === 0}>
            {list.data.map((u) => (
              <tr key={u.id}>
                <Td>{u.full_name}</Td>
                <Td>{u.email}</Td>
                <Td>
                  <Badge tone={u.status === 'active' ? 'ok' : 'warn'}>{u.status}</Badge>
                </Td>
                <Td>
                  <div className="flex gap-2">
                    {u.status !== 'suspended' && u.status !== 'disabled' && (
                      <button type="button" disabled={busy === u.id} className="text-sm text-rose-700 hover:underline" onClick={() => void act(u.id, 'suspend')}>
                        Suspend
                      </button>
                    )}
                    {u.status !== 'disabled' && (
                      <button type="button" disabled={busy === u.id} className="text-sm text-rose-700 hover:underline" onClick={() => void act(u.id, 'disable')}>
                        Disable
                      </button>
                    )}
                    {(u.status === 'suspended' || u.status === 'disabled') && (
                      <button type="button" disabled={busy === u.id} className="text-sm text-brand-700 hover:underline" onClick={() => void act(u.id, 'reactivate')}>
                        Reactivate
                      </button>
                    )}
                  </div>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  )
}

export function SecurityLog() {
  const rows = useResource(() => get<SecurityEntry[]>('/admin/security-log?limit=200'), [])
  const integrity = useResource(() => get<{ chain_intact: boolean; first_broken_seq: number | null }>('/admin/audit/integrity'), [])
  return (
    <>
      <PageHeader title="Security log" subtitle="Infrastructure security events (record class RET-01). Separate from the governance audit trail." />
      {integrity.data && (
        <div className="mb-4">
          <Alert tone={integrity.data.chain_intact ? 'success' : 'error'} testId="chain-status">
            Governance audit hash chain: {integrity.data.chain_intact ? 'intact' : `broken at entry ${integrity.data.first_broken_seq}`}
          </Alert>
        </div>
      )}
      <Card>
        {rows.error ? (
          <ErrorState error={rows.error} />
        ) : !rows.data ? (
          <Loading />
        ) : (
          <Table headers={['Time', 'Event', 'Outcome', 'User', 'IP', 'Details']} empty={rows.data.length === 0}>
            {rows.data.map((e) => (
              <tr key={e.id}>
                <Td>{fmtDate(e.occurred_at)}</Td>
                <Td>{e.event_type}</Td>
                <Td>
                  <Badge tone={e.outcome === 'success' ? 'ok' : 'error'}>{e.outcome}</Badge>
                </Td>
                <Td>
                  <span className="font-mono text-xs">{e.user_id?.slice(0, 8) ?? '—'}</span>
                </Td>
                <Td>{e.client_ip ?? '—'}</Td>
                <Td>
                  <code className="block max-w-sm truncate text-xs">{JSON.stringify(e.details)}</code>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  )
}

export function Diagnostics() {
  const d = useResource(() => get<Record<string, unknown>>('/admin/diagnostics'), [])
  return (
    <>
      <PageHeader title="Diagnostics" subtitle="Detailed component information (restricted; the public health endpoint is minimal)." />
      <Card>
        {d.error ? (
          <ErrorState error={d.error} />
        ) : !d.data ? (
          <Loading />
        ) : (
          <pre className="overflow-x-auto text-xs" data-testid="diagnostics">
            {JSON.stringify(d.data, null, 2)}
          </pre>
        )}
      </Card>
    </>
  )
}
