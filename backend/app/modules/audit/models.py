from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RecordClass(Base):
    """Record classes from Retention_Policy_SA-4b (RET-01..RET-14). Automatic disposal is
    disabled for every class in F2 (CHECK constraint) - policies remain unresolved."""

    __tablename__ = "record_classes"
    __table_args__ = (CheckConstraint("NOT automatic_disposal_enabled", name="no_auto_disposal"),)
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    basis_type: Mapped[str] = mapped_column(String(120), nullable=False)
    statutory_minimum_days: Mapped[int | None] = mapped_column(Integer)
    configured_retention_days: Mapped[int | None] = mapped_column(Integer)
    policy_status: Mapped[str] = mapped_column(String(120), nullable=False)
    automatic_disposal_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )


class GovernanceAuditEntry(Base):
    """GovernanceAuditTrail (RET-12): append-only, hash-chained research-governance history."""

    __tablename__ = "governance_audit_trail"
    __table_args__ = (
        CheckConstraint("outcome IN ('success','denied','failure')", name="outcome"),
        Index("ix_governance_audit_trail_institution_time", "institution_id", "occurred_at"),
        Index("ix_governance_audit_trail_object", "object_type", "object_id"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    actor_roles: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False, server_default="{}")
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    institution_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("institutions.id"))
    committee_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    object_type: Mapped[str | None] = mapped_column(String(64))
    object_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    record_class: Mapped[str] = mapped_column(
        ForeignKey("record_classes.id"), nullable=False, server_default="RET-12"
    )
    # Set by the append trigger under an advisory lock (tamper-evident chain).
    chain_seq: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    prev_hash: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    entry_hash: Mapped[bytes | None] = mapped_column(LargeBinary(32))


class SecurityLogEntry(Base):
    """SecurityLog (RET-01): infrastructure/authentication events, minimised, append-only."""

    __tablename__ = "security_log"
    __table_args__ = (
        CheckConstraint("outcome IN ('success','failure','denied')", name="outcome"),
        Index("ix_security_log_time", "occurred_at"),
        Index("ix_security_log_event", "event_type", "occurred_at"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    source_system: Mapped[str] = mapped_column(String(64), nullable=False, server_default="ethiclens-api")
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    client_ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(200))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    record_class: Mapped[str] = mapped_column(
        ForeignKey("record_classes.id"), nullable=False, server_default="RET-01"
    )
