import { useState } from 'react'
import { Alert, Badge, Button, Card, ErrorState, Field, Form, Loading, PageHeader, Select, Table, Td, fmtDate } from '../../components/ui'
import { useResource } from '../../hooks/useResource'
import { get, post } from '../../lib/http'
import {
  APPOINTMENT_CATEGORIES,
  INSTITUTION_GRANTABLE,
  roleLabel,
  type Appointment,
  type AuditEntry,
  type Committee,
  type Member,
  type RoleAssignment,
} from '../../lib/types'
import { useSession } from '../../session'

function useInstitution(id: string) {
  const { summary, can } = useSession()
  const inst = summary?.institutions.find((i) => i.id === id)
  return { inst, can: (p: string) => can(p, id) }
}

/** Inline "reason" prompt for audited state changes. */
function ReasonAction({ label, onConfirm, testId }: { label: string; onConfirm: (reason: string) => Promise<void>; testId?: string }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  if (!open)
    return (
      <Button variant="danger" onClick={() => setOpen(true)} testId={testId}>
        {label}
      </Button>
    )
  return (
    <Form
      submitLabel={`Confirm ${label.toLowerCase()}`}
      onSubmit={async () => {
        await onConfirm(reason)
        setOpen(false)
        setReason('')
      }}
    >
      <Field label="Reason (recorded in the audit trail)" name={`reason-${label}`} value={reason} onChange={setReason} />
    </Form>
  )
}

export function Members({ id }: { id: string }) {
  const { inst, can } = useInstitution(id)
  const members = useResource(() => get<Member[]>(`/institutions/${id}/members`), [id])
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState('')
  const [done, setDone] = useState<string | null>(null)
  return (
    <>
      <PageHeader title="People" subtitle={inst?.name ?? ''} />
      <div className="space-y-4">
        {can('institution.user.invite') && (
          <Card title="Invite a person">
            {done && (
              <div className="mb-3">
                <Alert tone="success" testId="invite-done">
                  {done}
                </Alert>
              </div>
            )}
            <Form
              submitLabel="Send invitation"
              testId="invite-form"
              onSubmit={async () => {
                await post(`/institutions/${id}/invitations`, { email, full_name: name, ...(role ? { role_key: role } : {}) })
                setDone(`Invitation sent to ${email}. They must activate the account from the email link.`)
                setEmail('')
                setName('')
                setRole('')
                members.reload()
              }}
            >
              <div className="grid gap-4 md:grid-cols-3">
                <Field label="Email address" name="invite-email" type="email" value={email} onChange={setEmail} />
                <Field label="Full name" name="invite-name" value={name} onChange={setName} />
                <Select
                  label="Initial role (optional)"
                  name="invite-role"
                  required={false}
                  value={role}
                  onChange={setRole}
                  options={INSTITUTION_GRANTABLE.map((r) => [r, roleLabel(r)])}
                />
              </div>
              <p className="text-xs text-slate-500">EC roles are not granted here: they derive from appointment records.</p>
            </Form>
          </Card>
        )}
        <Card title="Members">
          {members.error ? (
            <ErrorState error={members.error} />
          ) : !members.data ? (
            <Loading />
          ) : (
            <Table headers={['Name', 'Email', 'Account', 'Membership', 'Roles / appointments', '']} empty={members.data.length === 0}>
              {members.data.map((m) => (
                <tr key={m.membership_id} data-testid={`member-${m.user.email}`}>
                  <Td>{m.user.full_name}</Td>
                  <Td>{m.user.email}</Td>
                  <Td>
                    <Badge tone={m.user.status === 'active' ? 'ok' : 'warn'}>{m.user.status}</Badge>
                  </Td>
                  <Td>
                    <Badge tone={m.membership_status === 'active' ? 'ok' : 'warn'}>{m.membership_status}</Badge>
                  </Td>
                  <Td>{[...m.roles.map(roleLabel), ...m.appointment_categories.map((c) => `EC: ${c.replace(/_/g, ' ')}`)].join(', ') || '—'}</Td>
                  <Td>
                    {can('institution.membership.manage') &&
                      (m.membership_status === 'active' ? (
                        <ReasonAction
                          label="Suspend"
                          onConfirm={async (reason) => {
                            await post(`/institutions/${id}/members/${m.user.id}/suspend`, { reason })
                            members.reload()
                          }}
                        />
                      ) : (
                        <ReasonAction
                          label="Reactivate"
                          onConfirm={async (reason) => {
                            await post(`/institutions/${id}/members/${m.user.id}/reactivate`, { reason })
                            members.reload()
                          }}
                        />
                      ))}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  )
}

export function Roles({ id }: { id: string }) {
  const { inst, can } = useInstitution(id)
  const list = useResource(() => get<RoleAssignment[]>(`/institutions/${id}/role-assignments`), [id])
  const people = useResource(() => get<{ id: string; full_name: string }[]>(`/institutions/${id}/people`), [id])
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState('')
  const [until, setUntil] = useState('')
  return (
    <>
      <PageHeader title="Roles" subtitle={`${inst?.name ?? ''} · direct role assignments (EC roles derive from appointments)`} />
      <div className="space-y-4">
        {can('institution.role.assign') && (
          <Card title="Grant a role">
            <Form
              submitLabel="Grant role"
              testId="grant-form"
              onSubmit={async () => {
                await post(`/institutions/${id}/role-assignments`, {
                  user_id: userId,
                  role_key: role,
                  ...(until ? { valid_until: new Date(`${until}T23:59:00`).toISOString() } : {}),
                })
                setUserId('')
                setRole('')
                setUntil('')
                list.reload()
              }}
            >
              <div className="grid gap-4 md:grid-cols-3">
                <Select label="Person" name="grant-user" value={userId} onChange={setUserId} options={(people.data ?? []).map((p) => [p.id, p.full_name])} />
                <Select label="Role" name="grant-role" value={role} onChange={setRole} options={INSTITUTION_GRANTABLE.map((r) => [r, roleLabel(r)])} />
                <Field label="Valid until (optional)" name="grant-until" type="date" required={false} value={until} onChange={setUntil} />
              </div>
              <p className="text-xs text-slate-500">
                You cannot grant roles to yourself. Institution administrator and Head of Institution are assigned by the
                platform; EC roles require an appointment record.
              </p>
            </Form>
          </Card>
        )}
        <Card title="Assignments (including history)">
          {list.error ? (
            <ErrorState error={list.error} />
          ) : !list.data ? (
            <Loading />
          ) : (
            <Table headers={['Person', 'Role', 'Status', 'Valid', 'Granted', '']} empty={list.data.length === 0}>
              {list.data.map((r) => (
                <tr key={r.id}>
                  <Td>{r.user.full_name}</Td>
                  <Td>{roleLabel(r.role_key)}</Td>
                  <Td>
                    <Badge tone={r.currently_effective ? 'ok' : r.status === 'revoked' ? 'error' : 'warn'}>
                      {r.currently_effective ? 'effective' : r.status}
                    </Badge>
                  </Td>
                  <Td>
                    {fmtDate(r.valid_from)} → {r.valid_until ? fmtDate(r.valid_until) : 'until revoked'}
                  </Td>
                  <Td>{fmtDate(r.granted_at)}</Td>
                  <Td>
                    {r.status === 'active' && can('institution.role.assign') && (
                      <ReasonAction
                        label="Revoke"
                        onConfirm={async (reason) => {
                          await post(`/role-assignments/${r.id}/revoke`, { reason })
                          list.reload()
                        }}
                      />
                    )}
                    {r.revocation_reason && <span className="text-xs text-slate-500">{r.revocation_reason}</span>}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  )
}

export function Committees({ id }: { id: string }) {
  const { inst, can } = useInstitution(id)
  const list = useResource(() => get<Committee[]>(`/institutions/${id}/committees`), [id])
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  return (
    <>
      <PageHeader title="Ethics committees" subtitle={inst?.name ?? ''} />
      <div className="space-y-4">
        {can('institution.committee.manage') && (
          <Card title="Register a committee">
            <Form
              submitLabel="Create committee"
              onSubmit={async () => {
                await post(`/institutions/${id}/committees`, { code, name })
                setCode('')
                setName('')
                list.reload()
              }}
            >
              <div className="grid gap-4 md:grid-cols-2">
                <Field label="Code (A-Z, 0-9, -)" name="ec-code" value={code} onChange={(v) => setCode(v.toUpperCase())} />
                <Field label="Name" name="ec-name" value={name} onChange={setName} />
              </div>
            </Form>
          </Card>
        )}
        <Card title="Committees">
          {list.error ? (
            <ErrorState error={list.error} />
          ) : !list.data ? (
            <Loading />
          ) : (
            <Table headers={['Code', 'Name', 'Type', 'Status']} empty={list.data.length === 0}>
              {list.data.map((c) => (
                <tr key={c.id}>
                  <Td>
                    <a className="text-brand-700 hover:underline" href={`#/app/c/${c.id}`} data-testid={`committee-${c.code}`}>
                      {c.code}
                    </a>
                  </Td>
                  <Td>{c.name}</Td>
                  <Td>{c.committee_type.replace(/_/g, ' ')}</Td>
                  <Td>{c.status}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  )
}

export function Appointments({ committeeId }: { committeeId: string }) {
  const { summary } = useSession()
  const data = useResource(
    () => get<{ committee: Committee; timezone: string; appointments: Appointment[] }>(`/committees/${committeeId}/appointments`),
    [committeeId],
  )
  const instId = data.data?.committee.institution_id
  const canManage = !!summary?.institutions.find((i) => i.id === instId)?.permissions.includes('committee.appointment.manage')
  return (
    <>
      <PageHeader
        title={data.data ? `${data.data.committee.name}` : 'Committee'}
        subtitle={data.data ? `Appointments · privileges end at 23:59 (${data.data.timezone}) on the end date` : ''}
      />
      <div className="space-y-4">
        {canManage && instId && <RecordAppointment committeeId={committeeId} institutionId={instId} onDone={data.reload} />}
        <Card title="Appointments (including history)">
          {data.error ? (
            <ErrorState error={data.error} />
          ) : !data.data ? (
            <Loading />
          ) : (
            <Table headers={['Member', 'Category', 'Term', 'Letter', 'Status', 'Agreement', '']} empty={data.data.appointments.length === 0}>
              {data.data.appointments.map((a) => (
                <tr key={a.id} data-testid={`appointment-${a.letter_reference}`}>
                  <Td>{a.user.full_name}</Td>
                  <Td>
                    {a.category.replace(/_/g, ' ')}
                    <div className="text-xs text-slate-500">{roleLabel(a.derived_role)}</div>
                  </Td>
                  <Td>
                    {a.start_date} → {a.end_date ?? 'until further order'}
                  </Td>
                  <Td>{a.letter_reference}</Td>
                  <Td>
                    <Badge tone={a.currently_valid ? 'ok' : a.status === 'revoked' ? 'error' : 'warn'}>
                      {a.currently_valid ? 'valid' : a.status === 'active' ? 'not in term' : a.status}
                    </Badge>
                  </Td>
                  <Td>{a.confidentiality_agreement_at ? 'signed' : <Badge tone="warn">missing</Badge>}</Td>
                  <Td>
                    {canManage && (
                      <div className="flex flex-col gap-2">
                        {a.status === 'active' && (
                          <ReasonAction label="Suspend" onConfirm={async (reason) => { await post(`/appointments/${a.id}/suspend`, { reason }); data.reload() }} />
                        )}
                        {a.status === 'suspended' && (
                          <ReasonAction label="Reinstate" onConfirm={async (reason) => { await post(`/appointments/${a.id}/reinstate`, { reason }); data.reload() }} />
                        )}
                        {(a.status === 'active' || a.status === 'suspended') && (
                          <ReasonAction label="Revoke" testId={`revoke-${a.letter_reference}`} onConfirm={async (reason) => { await post(`/appointments/${a.id}/revoke`, { reason }); data.reload() }} />
                        )}
                        {!a.confidentiality_agreement_at && (
                          <Button
                            variant="secondary"
                            onClick={() =>
                              void post(`/appointments/${a.id}/confidentiality-agreement`, { signed_on: new Date().toISOString().slice(0, 10) }).then(data.reload)
                            }
                          >
                            Record agreement (today)
                          </Button>
                        )}
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  )
}

function RecordAppointment({ committeeId, institutionId, onDone }: { committeeId: string; institutionId: string; onDone: () => void }) {
  const people = useResource(() => get<{ id: string; full_name: string }[]>(`/institutions/${institutionId}/people`), [institutionId])
  const [f, setF] = useState({ user_id: '', category: '', letter: '', authority: 'Head of Institution', start: '', end: '', agreement: '' })
  const set = (k: keyof typeof f) => (v: string) => setF((x) => ({ ...x, [k]: v }))
  return (
    <Card title="Record an appointment">
      <Form
        submitLabel="Record appointment"
        testId="appointment-form"
        onSubmit={async () => {
          await post(`/committees/${committeeId}/appointments`, {
            user_id: f.user_id,
            category: f.category,
            affiliated: true,
            appointing_authority: f.authority,
            letter_reference: f.letter,
            start_date: f.start,
            ...(f.end ? { end_date: f.end } : {}),
            ...(f.agreement ? { confidentiality_agreement_on: f.agreement } : {}),
          })
          setF({ user_id: '', category: '', letter: '', authority: 'Head of Institution', start: '', end: '', agreement: '' })
          onDone()
        }}
      >
        <div className="grid gap-4 md:grid-cols-3">
          <Select label="Person" name="ap-user" value={f.user_id} onChange={set('user_id')} options={(people.data ?? []).map((p) => [p.id, p.full_name])} />
          <Select label="Category" name="ap-category" value={f.category} onChange={set('category')} options={APPOINTMENT_CATEGORIES} />
          <Field label="Appointment letter reference" name="ap-letter" value={f.letter} onChange={set('letter')} />
          <Field label="Appointing authority" name="ap-authority" value={f.authority} onChange={set('authority')} />
          <Field label="Start date" name="ap-start" type="date" value={f.start} onChange={set('start')} />
          <Field label="End date (blank = until further order)" name="ap-end" type="date" required={false} value={f.end} onChange={set('end')} />
          <Field label="Confidentiality agreement signed on" name="ap-agreement" type="date" required={false} value={f.agreement} onChange={set('agreement')} />
        </div>
        <p className="text-xs text-slate-500">
          You cannot appoint yourself. A Head of Institution cannot hold an EC appointment. Recording an appointment does
          not implement the full appointment lifecycle (training, renewal reminders) - planned for later checkpoints.
        </p>
      </Form>
    </Card>
  )
}

export function Audit({ id }: { id: string }) {
  const { inst } = useInstitution(id)
  const rows = useResource(() => get<AuditEntry[]>(`/institutions/${id}/audit?limit=200`), [id])
  return (
    <>
      <PageHeader title="Governance audit trail" subtitle={`${inst?.name ?? ''} · append-only, hash-chained (record class RET-12)`} />
      <Card>
        {rows.error ? (
          <ErrorState error={rows.error} />
        ) : !rows.data ? (
          <Loading />
        ) : (
          <Table headers={['#', 'Time', 'Action', 'Outcome', 'Object', 'Details']} empty={rows.data.length === 0}>
            {rows.data.map((e) => (
              <tr key={e.seq}>
                <Td>{e.seq}</Td>
                <Td>{fmtDate(e.occurred_at)}</Td>
                <Td>{e.action}</Td>
                <Td>
                  <Badge tone={e.outcome === 'success' ? 'ok' : 'error'}>{e.outcome}</Badge>
                </Td>
                <Td>{e.object_type ?? '—'}</Td>
                <Td>
                  <code className="block max-w-md truncate text-xs">{JSON.stringify(e.details)}</code>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  )
}
