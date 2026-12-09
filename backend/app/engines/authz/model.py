from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

# Appointment category -> derived role (FR-APP-15: category drives composition/role;
# specialisations never do). Permissions of these roles are in migration 0003.
CATEGORY_ROLE = {
    "chair": "ec_chair",
    "vice_chair": "ec_vice_chair",
    "member_secretary": "ec_member_secretary",
    "alternate_member_secretary": "ec_alternate_member_secretary",
    "basic_medical_scientist": "ec_member",
    "clinician": "ec_member",
    "legal_expert": "ec_member",
    "social_scientist": "ec_member",
    "lay_person": "ec_member",
    "alternate_member": "ec_alternate_member",
    "special_invitee": "ec_special_invitee",
}
# Officials with committee-wide access to the committee's studies (except when conflicted).
COMMITTEE_WIDE_ROLES = {"ec_chair", "ec_member_secretary"}
# Appointment roles that may be assigned as primary/secondary reviewer.
REVIEWER_ROLES = {"ec_chair", "ec_vice_chair", "ec_member_secretary", "ec_member"}
# Categories limited to a single active holder per committee.
SINGLE_HOLDER_CATEGORIES = {"chair", "vice_chair", "member_secretary"}
# Pairs rejected at assignment (FR-IAM-01): Head of Institution may not hold an EC appointment.
INCOMPATIBLE_WITH_APPOINTMENT = {"head_of_institution"}


@dataclass(frozen=True)
class AppointmentView:
    id: uuid.UUID
    institution_id: uuid.UUID
    committee_id: uuid.UUID
    category: str
    status: str
    start_date: date
    end_date: date | None
    timezone: str
    confidentiality_agreement_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class RoleAssignmentView:
    id: uuid.UUID
    role_key: str
    institution_id: uuid.UUID | None
    committee_id: uuid.UUID | None
    study_id: uuid.UUID | None
    status: str
    valid_from: datetime
    valid_until: datetime | None
    confidentiality_agreement_at: datetime | None


@dataclass(frozen=True)
class Grant:
    role_key: str
    source: str  # "assignment" | "appointment"
    institution_id: uuid.UUID | None
    committee_id: uuid.UUID | None
    study_id: uuid.UUID | None
    confidentiality_ok: bool
    appointment_id: uuid.UUID | None = None


@dataclass
class Subject:
    user_id: uuid.UUID
    user_status: str
    mfa_enrolled: bool
    session_mfa_verified: bool
    active_institutions: set[uuid.UUID] = field(default_factory=set)  # membership AND institution active
    role_assignments: list[RoleAssignmentView] = field(default_factory=list)
    appointments: list[AppointmentView] = field(default_factory=list)


@dataclass(frozen=True)
class StudyFacts:
    id: uuid.UUID
    institution_id: uuid.UUID
    committee_id: uuid.UUID
    owner_user_id: uuid.UUID
    # facts about the SUBJECT for this study
    recused: bool
    active_assignment_appointment_ids: frozenset[uuid.UUID]
    has_active_assignment: bool


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    via_role: str | None = None

    def __bool__(self) -> bool:
        return self.allowed


ALLOW = "allowed"
