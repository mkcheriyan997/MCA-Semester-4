import { useState } from 'react'
import { Alert, Badge, Card, ErrorState, Field, Form, Loading, PageHeader, Select, Table, Td, fmtDate } from '../../components/ui'
import { useResource } from '../../hooks/useResource'
import { ApiError, get, post } from '../../lib/http'
import type { Appointment, StudyListItem, UserBrief } from '../../lib/types'
import { useSession } from '../../session'

const ACTION_LABEL: Record<string, string> = {
  'study.owner.read': 'View own submission summary',
  'study.read_confidential': 'Read confidential review material',
  'study.review.submit': 'Submit a review',
  'study.vote.cast': 'Eligible to vote (no voting in F2)',
  'study.conflict.declare': 'Declare a conflict of interest',
}

export function StudyList() {
  const r = useResource(() => get<StudyListItem[]>('/me/studies'), [])
  return (
    <>
      <PageHeader title="My studies" subtitle="Synthetic fixture studies you can access through an assignment, a committee office, ownership, or a recusal record." />
      {r.error ? (
        <ErrorState error={r.error} />
      ) : !r.data ? (
        <Loading />
      ) : (
        <Card>
          <Table headers={['Reference', 'Title', 'Your access']} empty={r.data.length === 0}>
            {r.data.map((s) => (
              <tr key={s.id}>
                <Td>
                  <a className="text-brand-700 hover:underline" href={`#/app/studies/${s.id}`} data-testid={`study-${s.reference_code}`}>
                    {s.reference_code}
                  </a>
                </Td>
                <Td>{s.title}</Td>
                <Td>
                  {s.recused ? (
                    <Badge tone="error">recused</Badge>
                  ) : s.access['study.read_confidential'] ? (
                    <Badge tone="ok">confidential</Badge>
                  ) : (
                    <Badge>summary</Badge>
                  )}
                </Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </>
  )
}

interface StudyDetailData {
  id: string
  reference_code: string
  title: string
  committee_id: string
  access_level: string
  confidential_section?: string
}
interface AccessData {
  recused: boolean
  assigned: boolean
  decisions: Record<string, { allowed: boolean; reason: string }>
}
interface AssignmentsData {
  assignments: { id: string; user: UserBrief; assignment_role: string; status: string; assigned_at: string }[]
  conflicts: { id: string; user: UserBrief; recused: boolean; declared_at: string }[]
}

export function StudyDetail({ id }: { id: string }) {
  const { summary } = useSession()
  const study = useResource(() => get<StudyDetailData>(`/studies/${id}`), [id])
  const access = useResource(() => get<AccessData>(`/studies/${id}/access`), [id])
  const [nature, setNature] = useState('')
  const [declared, setDeclared] = useState(false)

  const inst = summary?.institutions.find((i) => i.permissions.includes('committee.assignment.manage'))
  return (
    <>
      <PageHeader title="Study" subtitle="Synthetic placeholder record used to demonstrate study-level access control (no real proposal content)." />
      <div className="space-y-4">
        {study.error ? (
          <ErrorState error={study.error} />
        ) : study.data ? (
          <Card title={`${study.data.reference_code} · ${study.data.title}`}>
            <p className="text-sm">
              Access level: <Badge tone={study.data.access_level === 'confidential' ? 'ok' : 'neutral'}>{study.data.access_level}</Badge>
            </p>
            {study.data.confidential_section && (
              <p className="mt-3 rounded bg-slate-50 p-3 text-sm text-slate-700" data-testid="confidential-section">
                {study.data.confidential_section}
              </p>
            )}
          </Card>
        ) : (
          <Loading />
        )}
        {access.data && (
          <Card title="Why you can (or cannot) do things here">
            <ul className="space-y-1 text-sm" data-testid="access-explain">
              {Object.entries(access.data.decisions).map(([k, d]) => (
                <li key={k} className="flex justify-between gap-3">
                  <span>{ACTION_LABEL[k] ?? k}</span>
                  <span>{d.allowed ? <Badge tone="ok">allowed</Badge> : <Badge tone="error">{d.reason.replace(/_/g, ' ')}</Badge>}</span>
                </li>
              ))}
            </ul>
            {access.data.decisions['study.conflict.declare']?.allowed && !access.data.recused && !declared && (
              <div className="mt-4 border-t border-slate-100 pt-4">
                <Form
                  submitLabel="Declare conflict and recuse"
                  testId="declare-conflict"
                  onSubmit={async () => {
                    await post(`/studies/${id}/conflicts`, { nature })
                    setDeclared(true)
                    access.reload()
                    study.reload()
                  }}
                >
                  <Field label="Nature of the conflict" name="nature" value={nature} onChange={setNature} />
                </Form>
              </div>
            )}
            {(access.data.recused || declared) && (
              <div className="mt-3">
                <Alert tone="warn" testId="recused-banner">
                  You are recused from this study. Confidential material and review actions are unavailable to you.
                </Alert>
              </div>
            )}
          </Card>
        )}
        {inst && study.data && <AssignmentPanel studyId={id} committeeId={study.data.committee_id} institutionId={inst.id} />}
      </div>
    </>
  )
}

function AssignmentPanel({ studyId, committeeId, institutionId }: { studyId: string; committeeId: string; institutionId: string }) {
  const data = useResource(() => get<AssignmentsData>(`/studies/${studyId}/assignments`), [studyId])
  const members = useResource(
    () => get<{ appointments: Appointment[] }>(`/committees/${committeeId}/appointments`).then((r) => r.appointments.filter((a) => a.currently_valid)),
    [committeeId],
  )
  const people = useResource(() => get<{ id: string; full_name: string }[]>(`/institutions/${institutionId}/people`), [institutionId])
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState('')
  const [expert, setExpert] = useState('')
  const [until, setUntil] = useState('')
  if (data.error instanceof ApiError && data.error.status === 403) return null // not the manager for this committee
  return (
    <Card title="Review assignments (Member Secretary)">
      {data.error ? <ErrorState error={data.error} /> : null}
      {data.data && (
        <Table headers={['Person', 'Role', 'Status', 'Assigned']} empty={data.data.assignments.length === 0}>
          {data.data.assignments.map((a) => (
            <tr key={a.id}>
              <Td>{a.user.full_name}</Td>
              <Td>{a.assignment_role.replace(/_/g, ' ')}</Td>
              <Td>{a.status}</Td>
              <Td>{fmtDate(a.assigned_at)}</Td>
            </tr>
          ))}
        </Table>
      )}
      {data.data && data.data.conflicts.length > 0 && (
        <p className="mt-3 text-sm text-slate-600">
          Recused: {data.data.conflicts.map((c) => c.user.full_name).join(', ')}
        </p>
      )}
      <div className="mt-4 grid gap-6 md:grid-cols-2">
        <Form
          submitLabel="Assign"
          testId="assign-form"
          onSubmit={async () => {
            await post(`/studies/${studyId}/assignments`, { user_id: userId, assignment_role: role })
            setUserId('')
            data.reload()
          }}
        >
          <Select
            label="Person"
            name="assignee"
            value={userId}
            onChange={setUserId}
            options={[
              ...(members.data ?? []).map((a) => [a.user.id, `${a.user.full_name} (${a.category.replace(/_/g, ' ')})`] as [string, string]),
              ...(people.data ?? [])
                .filter((p) => !(members.data ?? []).some((a) => a.user.id === p.id))
                .map((p) => [p.id, `${p.full_name} (engaged expert only)`] as [string, string]),
            ]}
          />
          <Select
            label="Assignment"
            name="assignment-role"
            value={role}
            onChange={setRole}
            options={[
              ['primary_reviewer', 'Primary reviewer'],
              ['secondary_reviewer', 'Secondary reviewer'],
              ['subject_expert', 'Subject expert'],
            ]}
          />
        </Form>
        <Form
          submitLabel="Engage external expert"
          testId="expert-form"
          onSubmit={async () => {
            await post(`/studies/${studyId}/experts`, {
              user_id: expert,
              valid_until: new Date(`${until}T23:59:00`).toISOString(),
              confidentiality_agreement_on: new Date().toISOString().slice(0, 10),
            })
            setExpert('')
          }}
        >
          <Select label="Person" name="expert" value={expert} onChange={setExpert} options={(people.data ?? []).map((p) => [p.id, p.full_name])} />
          <Field label="Engagement ends on" name="until" type="date" value={until} onChange={setUntil} hint="Maximum 180 days. Records a signed confidentiality agreement dated today." />
        </Form>
      </div>
    </Card>
  )
}
