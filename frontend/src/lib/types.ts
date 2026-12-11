export interface InstitutionAccess {
  id: string
  code: string | null
  name: string | null
  is_synthetic: boolean | null
  roles: string[]
  role_names: string[]
  permissions: string[]
  committees: string[]
}

export type MfaState = 'not_required' | 'verified' | 'required' | 'enrollment_required'

export interface SessionSummary {
  user: { id: string; email: string; full_name: string; is_synthetic: boolean }
  mfa: { state: MfaState; enrolled: boolean }
  session: { idle_expires_at: string; absolute_expires_at: string }
  platform: { roles: string[]; permissions: string[] }
  institutions: InstitutionAccess[]
}

export interface UserBrief {
  id: string
  full_name?: string
  email?: string
  status?: string
}

export interface Institution {
  id: string
  code: string
  name: string
  timezone: string
  status: string
  is_synthetic: boolean
}

export interface Committee {
  id: string
  institution_id: string
  code: string
  name: string
  committee_type: string
  registration_no: string | null
  status: string
  is_synthetic: boolean
}

export interface Member {
  membership_id: string
  membership_status: string
  user: UserBrief
  roles: string[]
  appointment_categories: string[]
}

export interface RoleAssignment {
  id: string
  user: UserBrief
  role_key: string
  committee_id: string | null
  study_id: string | null
  status: string
  currently_effective: boolean
  valid_from: string
  valid_until: string | null
  granted_at: string
  revoked_at: string | null
  revocation_reason: string | null
}

export interface Appointment {
  id: string
  committee_id: string
  user: UserBrief
  category: string
  derived_role: string
  affiliated: boolean
  appointing_authority: string
  letter_reference: string
  tor_reference: string | null
  start_date: string
  end_date: string | null
  expires_at: string | null
  status: string
  currently_valid: boolean
  confidentiality_agreement_at: string | null
  status_reason: string | null
}

export interface StudyListItem {
  id: string
  reference_code: string
  title: string
  committee_id: string
  recused: boolean
  assigned: boolean
  access: Record<string, boolean>
}

export interface AuditEntry {
  seq: number
  occurred_at: string
  actor_user_id: string | null
  actor_roles: string[]
  action: string
  outcome: string
  object_type: string | null
  object_id: string | null
  details: Record<string, unknown>
}

export interface SecurityEntry {
  id: number
  occurred_at: string
  event_type: string
  outcome: string
  user_id: string | null
  client_ip: string | null
  details: Record<string, unknown>
}

export const ROLE_LABELS: Record<string, string> = {
  platform_admin: 'Platform administrator',
  institution_admin: 'Institution administrator',
  head_of_institution: 'Head of Institution',
  institution_auditor: 'Institution auditor',
  ec_secretariat_staff: 'EC secretariat staff',
  finance_officer: 'Finance officer',
  researcher: 'Researcher',
  external_expert: 'External subject expert',
  ec_chair: 'EC Chairperson',
  ec_vice_chair: 'EC Vice-Chairperson',
  ec_member_secretary: 'EC Member Secretary',
  ec_alternate_member_secretary: 'EC Alternate Member Secretary',
  ec_member: 'EC Member',
  ec_alternate_member: 'EC Alternate Member',
  ec_special_invitee: 'EC Special Invitee',
  knowledge_steward: 'Knowledge steward',
  platform_knowledge_steward: 'Platform knowledge steward',
}

export const INSTITUTION_GRANTABLE = ['institution_auditor', 'ec_secretariat_staff', 'finance_officer', 'researcher', 'knowledge_steward']

export const APPOINTMENT_CATEGORIES: [string, string][] = [
  ['chair', 'Chairperson'],
  ['vice_chair', 'Vice-Chairperson'],
  ['member_secretary', 'Member Secretary'],
  ['alternate_member_secretary', 'Alternate Member Secretary'],
  ['basic_medical_scientist', 'Basic medical scientist'],
  ['clinician', 'Clinician'],
  ['legal_expert', 'Legal expert'],
  ['social_scientist', 'Social scientist / ethicist'],
  ['lay_person', 'Lay person'],
  ['alternate_member', 'Alternate member'],
  ['special_invitee', 'Special invitee'],
]

export const roleLabel = (k: string) => ROLE_LABELS[k] ?? k
