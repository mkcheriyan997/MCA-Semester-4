"""Synthetic development/test fixtures (never production). Every record is flagged
is_synthetic; emails use the reserved .test TLD; passwords and TOTP secrets are random
per run and are only returned to the caller (tests, or the gitignored .run/ file).

Runs on the OWNER connection: fixtures model state that in a real deployment would be
created through the audited API by appropriately authorised people.
"""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import PasswordService, SecretBox, b32_secret, normalize_email
from app.modules.governance.models import (
    Appointment,
    ConflictDeclaration,
    EthicsCommittee,
    Institution,
    InstitutionMembership,
    ReviewAssignment,
    RoleAssignment,
    Study,
)
from app.modules.identity.models import MfaEnrollment, User


@dataclass
class SeedUser:
    key: str
    id: uuid.UUID
    email: str
    password: str
    full_name: str
    totp_secret: str | None = None


@dataclass
class World:
    suffix: str
    users: dict[str, SeedUser] = field(default_factory=dict)
    institutions: dict[str, uuid.UUID] = field(default_factory=dict)
    committees: dict[str, uuid.UUID] = field(default_factory=dict)
    studies: dict[str, uuid.UUID] = field(default_factory=dict)
    appointments: dict[str, uuid.UUID] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "suffix": self.suffix,
            "users": {k: vars(u) | {"id": str(u.id)} for k, u in self.users.items()},
            "institutions": {k: str(v) for k, v in self.institutions.items()},
            "committees": {k: str(v) for k, v in self.committees.items()},
            "studies": {k: str(v) for k, v in self.studies.items()},
            "appointments": {k: str(v) for k, v in self.appointments.items()},
        }


def random_password() -> str:
    return "Syn-" + secrets.token_urlsafe(15)


class Seeder:
    def __init__(self, db: Session, s: Settings, *, preenroll_mfa: bool, suffix: str | None = None, now=None):
        self.db, self.s = db, s
        self.pw = PasswordService(s)
        self.box = SecretBox.from_settings(s)
        self.preenroll = preenroll_mfa
        self.now: datetime = now or datetime.now().astimezone()
        self.world = World(suffix or secrets.token_hex(3))

    # -- primitives ------------------------------------------------------------------
    def user(self, key: str, name: str, *, staff: bool = True, status: str = "active") -> SeedUser:
        email = f"{key.replace('_', '.')}.{self.world.suffix}@example.test"
        pw = random_password()
        u = User(
            id=uuid.uuid4(),
            email=email,
            email_normalized=normalize_email(email),
            full_name=name,
            password_hash=self.pw.hash(pw),
            status=status,
            email_verified_at=self.now,
            password_changed_at=self.now,
            status_changed_at=self.now,
            is_synthetic=True,
        )
        self.db.add(u)
        self.db.flush()
        su = SeedUser(key, u.id, email, pw, name)
        if staff and self.preenroll:
            secret = b32_secret()
            self.db.add(
                MfaEnrollment(
                    user_id=u.id,
                    secret_ciphertext=self.box.encrypt(secret, u.id),
                    status="active",
                    confirmed_at=self.now,
                )
            )
            su.totp_secret = secret
        self.world.users[key] = su
        return su

    def institution(self, key: str, name: str) -> uuid.UUID:
        i = Institution(
            id=uuid.uuid4(),
            code=f"SYN-{key}-{self.world.suffix}".upper(),
            name=name,
            timezone=self.s.default_timezone,
            is_synthetic=True,
        )
        self.db.add(i)
        self.db.flush()
        self.world.institutions[key] = i.id
        return i.id

    def committee(self, key: str, inst: uuid.UUID, name: str) -> uuid.UUID:
        c = EthicsCommittee(
            id=uuid.uuid4(), institution_id=inst, code=f"EC-{key}".upper(), name=name, is_synthetic=True
        )
        self.db.add(c)
        self.db.flush()
        self.world.committees[key] = c.id
        return c.id

    def member(self, inst: uuid.UUID, user: SeedUser) -> None:
        self.db.add(InstitutionMembership(institution_id=inst, user_id=user.id, status="active"))
        self.db.flush()

    def role(
        self,
        user: SeedUser,
        role_key: str,
        inst: uuid.UUID | None = None,
        *,
        granted_by: SeedUser | None = None,
        committee: uuid.UUID | None = None,
        study: uuid.UUID | None = None,
        valid_until: datetime | None = None,
        agreement: bool = False,
    ) -> uuid.UUID:
        r = RoleAssignment(
            user_id=user.id,
            role_key=role_key,
            institution_id=inst,
            committee_id=committee,
            study_id=study,
            valid_from=self.now - timedelta(days=1),
            valid_until=valid_until,
            confidentiality_agreement_at=self.now - timedelta(days=1) if agreement else None,
            granted_by=granted_by.id if granted_by else None,
        )
        self.db.add(r)
        self.db.flush()
        return r.id

    def appoint(
        self,
        key: str,
        user: SeedUser,
        inst: uuid.UUID,
        committee: uuid.UUID,
        category: str,
        *,
        recorded_by: SeedUser,
        start: date | None = None,
        end: date | None = None,
        agreement: bool = True,
    ) -> uuid.UUID:
        a = Appointment(
            id=uuid.uuid4(),
            institution_id=inst,
            committee_id=committee,
            user_id=user.id,
            category=category,
            affiliated=True,
            appointing_authority="Head of Institution (synthetic)",
            letter_reference=f"SYN/EC/{self.world.suffix}/{key}".upper(),
            start_date=start or (self.now.date() - timedelta(days=60)),
            end_date=end,
            confidentiality_agreement_at=self.now - timedelta(days=59) if agreement else None,
            recorded_by=recorded_by.id,
        )
        self.db.add(a)
        self.db.flush()
        self.world.appointments[key] = a.id
        return a.id

    def study(self, key: str, inst: uuid.UUID, committee: uuid.UUID, owner: SeedUser, title: str) -> uuid.UUID:
        st = Study(
            id=uuid.uuid4(),
            institution_id=inst,
            committee_id=committee,
            owner_user_id=owner.id,
            reference_code=f"SYN-{key}-{self.world.suffix}".upper(),
            title=title,
            is_synthetic=True,
        )
        self.db.add(st)
        self.db.flush()
        self.world.studies[key] = st.id
        return st.id

    # -- scenario -----------------------------------------------------------------------------
    def build(self, with_platform_admin: bool = True) -> World:
        if with_platform_admin:
            self.role(self.user("platform_admin", "Synthetic Platform Admin"), "platform_admin")
        a = self.institution("A", "Synthetic Institute A (demo)")
        b = self.institution("B", "Synthetic Institute B (demo)")
        ec_a = self.committee("A", a, "Synthetic Ethics Committee A")
        ec_b = self.committee("B", b, "Synthetic Ethics Committee B")
        u = self.user
        people = {
            "admin_a": (a, "Synthetic Admin A"),
            "hoi_a": (a, "Synthetic Head A"),
            "chair_a": (a, "Synthetic Chair A"),
            "ms_a": (a, "Synthetic Member Secretary A"),
            "member_a": (a, "Synthetic Reviewer A"),
            "member2_a": (a, "Synthetic Member A2"),
            "conflicted_a": (a, "Synthetic Conflicted Member A"),
            "auditor_a": (a, "Synthetic Auditor A"),
            "expert_a": (a, "Synthetic Subject Expert"),
            "admin_b": (b, "Synthetic Admin B"),
            "hoi_b": (b, "Synthetic Head B"),
            "member_b": (b, "Synthetic Reviewer B"),
        }
        for key, (inst, name) in people.items():
            self.member(inst, u(key, name))
        researcher = u("researcher_a", "Synthetic Researcher A", staff=False)
        self.member(a, researcher)
        w = self.world.users
        pa = w.get("platform_admin")
        for inst, adm, hoi in ((a, "admin_a", "hoi_a"), (b, "admin_b", "hoi_b")):
            self.role(w[adm], "institution_admin", inst, granted_by=pa)
            self.role(w[hoi], "head_of_institution", inst, granted_by=pa)
        self.role(w["auditor_a"], "institution_auditor", a, granted_by=w["admin_a"])
        self.role(researcher, "researcher", a, granted_by=w["admin_a"])
        hoi_a, hoi_b = w["hoi_a"], w["hoi_b"]
        self.appoint("chair_a", w["chair_a"], a, ec_a, "chair", recorded_by=hoi_a)
        self.appoint("ms_a", w["ms_a"], a, ec_a, "member_secretary", recorded_by=hoi_a)
        self.appoint("member_a", w["member_a"], a, ec_a, "clinician", recorded_by=hoi_a)
        self.appoint("member2_a", w["member2_a"], a, ec_a, "lay_person", recorded_by=hoi_a)
        self.appoint("conflicted_a", w["conflicted_a"], a, ec_a, "basic_medical_scientist", recorded_by=hoi_a)
        self.appoint("member_b", w["member_b"], b, ec_b, "clinician", recorded_by=hoi_b)
        s_a = self.study("A1", a, ec_a, researcher, "Synthetic protocol A1 (placeholder, no real data)")
        s_b = self.study("B1", b, ec_b, w["member_b"], "Synthetic protocol B1 (placeholder, no real data)")
        self.db.add(
            ReviewAssignment(
                institution_id=a,
                study_id=s_a,
                user_id=w["member_a"].id,
                appointment_id=self.world.appointments["member_a"],
                assignment_role="primary_reviewer",
                assigned_by=w["ms_a"].id,
            )
        )
        self.db.add(
            ReviewAssignment(
                institution_id=b,
                study_id=s_b,
                user_id=w["member_b"].id,
                appointment_id=self.world.appointments["member_b"],
                assignment_role="primary_reviewer",
                assigned_by=w["hoi_b"].id,
            )
        )
        self.db.add(
            ConflictDeclaration(
                institution_id=a,
                study_id=s_a,
                user_id=w["conflicted_a"].id,
                nature="Synthetic: co-investigator on a related grant",
                recused=True,
                declared_by=w["conflicted_a"].id,
            )
        )
        self.db.flush()
        return self.world
