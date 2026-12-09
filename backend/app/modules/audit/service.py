"""GovernanceAuditTrail and SecurityLog writers, plus the record-class retention interface.

Separation (DSEC-03):
* SecurityLog (RET-01): authentication and technical security events.
* GovernanceAuditTrail (RET-12): research-governance actions (accounts, roles,
  appointments, assignments, conflicts, bootstrap) and governance authorisation denials.

Secrets never enter either store: ``sanitize`` drops credential-like keys and bounds
sizes. Denials are written in an independent transaction so they persist even when the
request's own transaction rolls back.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import TenantContext, get_tenant_context, set_tenant_context
from app.modules.audit.models import RecordClass, SecurityLogEntry

log = logging.getLogger("ethiclens.audit")

_SECRET_MARKERS = ("password", "secret", "token", "recovery", "csrf", "cookie", "otp", "totp", "authorization")
_MAX_STR = 300


def sanitize(value: Any, depth: int = 0) -> Any:
    if depth > 3:
        return "[truncated]"
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:40]:
            key = str(k)[:64]
            if any(m in key.lower() for m in _SECRET_MARKERS):
                out[key] = "[redacted]"
            else:
                out[key] = sanitize(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [sanitize(v, depth + 1) for v in list(value)[:40]]
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, str):
        return value[:_MAX_STR]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:_MAX_STR]


@dataclass
class AuditActor:
    user_id: uuid.UUID | None
    roles: tuple[str, ...] = ()


def governance(
    db: Session,
    *,
    action: str,
    outcome: str,
    actor: AuditActor | None,
    institution_id: uuid.UUID | None = None,
    committee_id: uuid.UUID | None = None,
    object_type: str | None = None,
    object_id: Any = None,
    details: dict | None = None,
    correlation_id: str | None = None,
) -> None:
    # Plain INSERT without RETURNING: INSERT ... RETURNING requires the new row to pass the
    # RLS SELECT policy, but the runtime role may append entries it cannot read back
    # (platform-level records, denials). id/hash chain/time are set by the database.
    db.execute(
        _GOV_INSERT,
        {
            "correlation_id": correlation_id,
            "actor_user_id": actor.user_id if actor else None,
            "actor_roles": sorted(set(actor.roles)) if actor else [],
            "action": action,
            "outcome": outcome,
            "institution_id": institution_id,
            "committee_id": committee_id,
            "object_type": object_type,
            "object_id": str(object_id) if object_id is not None else None,
            "details": json.dumps(sanitize(details or {}), default=str),
        },
    )


_GOV_INSERT = text(
    "INSERT INTO governance_audit_trail (correlation_id, actor_user_id, actor_roles, action, outcome, "
    "institution_id, committee_id, object_type, object_id, details) VALUES (:correlation_id, :actor_user_id, "
    "CAST(:actor_roles AS varchar(64)[]), :action, :outcome, :institution_id, :committee_id, :object_type, "
    ":object_id, CAST(:details AS jsonb))"
)


def _valid_ip(value: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address(value)) if value else None
    except ValueError:
        return None


def security(
    db: Session,
    *,
    event_type: str,
    outcome: str,
    user_id: uuid.UUID | None = None,
    client_ip: str | None = None,
    user_agent: str | None = None,
    correlation_id: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        SecurityLogEntry(
            event_type=event_type,
            outcome=outcome,
            user_id=user_id,
            client_ip=_valid_ip(client_ip),
            user_agent=(user_agent or "")[:200] or None,
            correlation_id=correlation_id,
            details=sanitize(details or {}),
        )
    )


def write_independently(factory: sessionmaker, ctx: TenantContext, fn, **kwargs) -> None:
    """Persist an audit/security record in its own transaction (survives request rollback)."""
    try:
        with factory() as s:
            set_tenant_context(s, ctx)
            fn(s, **kwargs)
            s.commit()
    except Exception:  # noqa: BLE001 - never let audit failure mask the original outcome
        log.exception("audit_write_failed", extra={"audit_fn": getattr(fn, "__name__", "?")})


def context_of(db: Session) -> TenantContext:
    return get_tenant_context(db)


# --- retention interface (DSEC-11, FR-SEC-02) - evaluation only, never deletes ------------
@dataclass
class DisposalEvaluation:
    record_class: str
    permitted_by_policy: bool
    requires_recorded_override: bool
    disposal_mechanism_enabled: bool
    reasons: list[str]


def evaluate_disposal(db: Session, record_class_id: str, record_age_days: int) -> DisposalEvaluation:
    rc = db.execute(select(RecordClass).where(RecordClass.id == record_class_id)).scalar_one_or_none()
    if rc is None:
        return DisposalEvaluation(record_class_id, False, False, False, ["unknown record class"])
    reasons: list[str] = []
    permitted, override = False, False
    if rc.statutory_minimum_days is not None and record_age_days < rc.statutory_minimum_days:
        reasons.append(f"statutory minimum {rc.statutory_minimum_days} days not reached")
    elif rc.configured_retention_days is not None and record_age_days < rc.configured_retention_days:
        permitted, override = True, True
        reasons.append(
            f"between statutory minimum and configured {rc.configured_retention_days} days "
            "(PROPOSED): requires a recorded override"
        )
    elif rc.statutory_minimum_days is None and rc.configured_retention_days is None:
        reasons.append(f"retention policy unresolved ({rc.policy_status}); disposal refused")
    else:
        permitted = True
    if not rc.automatic_disposal_enabled:
        reasons.append("disposal mechanism not enabled (F2); legal-hold checks not yet implemented")
    return DisposalEvaluation(rc.id, permitted, override, rc.automatic_disposal_enabled, reasons)


def record_class_ids(db: Session) -> Iterable[str]:
    return db.execute(select(RecordClass.id).order_by(RecordClass.id)).scalars().all()
