import { useState } from 'react'
import { Alert, Button, Card, ErrorState, Field, Form, Loading, PageHeader, Table, Td, fmtDate } from '../../components/ui'
import { useResource } from '../../hooks/useResource'
import { get, patch, post } from '../../lib/http'
import { useSession } from '../../session'

interface Me {
  email: string
  full_name: string
  email_verified_at: string | null
  password_changed_at: string | null
  mfa_enrolled: boolean
  recovery_codes_remaining: number
}
interface SessionRow {
  id: string
  created_at: string
  last_seen_at: string
  user_agent: string | null
  current: boolean
}

export function Profile() {
  const { refresh } = useSession()
  const me = useResource(() => get<Me>('/me'), [])
  const sessions = useResource(() => get<SessionRow[]>('/me/sessions'), [])
  const [name, setName] = useState('')
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [next2, setNext2] = useState('')
  const [pwMsg, setPwMsg] = useState<string | null>(null)
  const [rcPw, setRcPw] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)

  if (me.error) return <ErrorState error={me.error} />
  if (!me.data) return <Loading />
  return (
    <>
      <PageHeader title="Profile & security" subtitle={me.data.email} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Profile">
          <Form
            submitLabel="Save name"
            onSubmit={async () => {
              await patch('/me', { full_name: name || me.data!.full_name })
              setName('')
              me.reload()
              await refresh()
            }}
          >
            <Field label="Full name" name="full-name" value={name || me.data.full_name} onChange={setName} autoComplete="name" />
          </Form>
          <p className="mt-3 text-xs text-slate-500">Email verified: {fmtDate(me.data.email_verified_at)}</p>
        </Card>
        <Card title="Change password">
          {pwMsg && (
            <div className="mb-3">
              <Alert tone="success" testId="password-changed">
                {pwMsg}
              </Alert>
            </div>
          )}
          <Form
            submitLabel="Change password"
            testId="change-password-form"
            onSubmit={async () => {
              if (next !== next2) throw new Error('The new passwords do not match.')
              const r = await post<{ message: string }>('/auth/password/change', { current_password: cur, new_password: next })
              setCur('')
              setNext('')
              setNext2('')
              setPwMsg(r.message)
              sessions.reload()
            }}
          >
            <Field label="Current password" name="current-password" type="password" autoComplete="current-password" value={cur} onChange={setCur} />
            <Field label="New password" name="new-password" type="password" autoComplete="new-password" value={next} onChange={setNext} hint="At least 12 characters." />
            <Field label="Repeat new password" name="new-password-2" type="password" autoComplete="new-password" value={next2} onChange={setNext2} />
          </Form>
          <p className="mt-3 text-xs text-slate-500">Last changed: {fmtDate(me.data.password_changed_at)}</p>
        </Card>
        {me.data.mfa_enrolled && (
          <Card title="Recovery codes">
            <p className="mb-3 text-sm text-slate-600">{me.data.recovery_codes_remaining} unused codes remain.</p>
            {codes ? (
              <>
                <Alert tone="warn">New codes (shown once). Previous codes no longer work.</Alert>
                <ul className="mt-3 grid grid-cols-2 gap-2 font-mono text-sm" data-testid="new-recovery-codes">
                  {codes.map((c) => (
                    <li key={c} className="rounded bg-slate-100 px-2 py-1 text-center">
                      {c}
                    </li>
                  ))}
                </ul>
                <div className="mt-3">
                  <Button variant="secondary" onClick={() => { setCodes(null); me.reload() }}>Done</Button>
                </div>
              </>
            ) : (
              <Form
                submitLabel="Generate new codes"
                onSubmit={async () => {
                  const r = await post<{ recovery_codes: string[] }>('/auth/mfa/recovery-codes', { password: rcPw })
                  setRcPw('')
                  setCodes(r.recovery_codes)
                }}
              >
                <Field label="Confirm with your password" name="rc-password" type="password" autoComplete="current-password" value={rcPw} onChange={setRcPw} />
              </Form>
            )}
          </Card>
        )}
        <Card title="Active sessions">
          {sessions.error ? (
            <ErrorState error={sessions.error} />
          ) : (
            <Table headers={['Started', 'Last active', 'Device', '']} empty={sessions.data?.length === 0}>
              {sessions.data?.map((s) => (
                <tr key={s.id}>
                  <Td>{fmtDate(s.created_at)}</Td>
                  <Td>{fmtDate(s.last_seen_at)}</Td>
                  <Td>
                    <span className="line-clamp-1 max-w-48 text-xs">{s.user_agent ?? '—'}</span>
                  </Td>
                  <Td>
                    {s.current ? (
                      <span className="text-xs text-slate-500">this session</span>
                    ) : (
                      <Button variant="danger" onClick={() => void post(`/me/sessions/${s.id}/revoke`).then(sessions.reload)}>
                        Sign out
                      </Button>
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
