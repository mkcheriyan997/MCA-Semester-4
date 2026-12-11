"""F2 database guarantees: runtime role, RLS isolation (incl. bypass attempts and pool
leakage), append-only audit with hash chain, composite tenant FKs, retention interface,
migrations (fresh / from F1 / downgrade), explicit bootstrap, Mailpit-only delivery,
and secret-free logs."""

from __future__ import annotations

import json
import logging
import urllib.request
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import make_engine
from app.db.session import TenantContext, session_factory, set_tenant_context
from app.modules.audit import service as audit
from tests.support.dbtools import alembic_config, disposable_database, downgrade, upgrade

pytestmark = pytest.mark.integration


def test_runtime_role_is_least_privileged(app_engine):
    with app_engine.connect() as c:
        row = c.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, current_user FROM pg_roles "
                "WHERE rolname = current_user"
            )
        ).one()
    assert row[:4] == (False, False, False, False) and row[4] == "ethiclens_app"


def test_no_context_sees_no_tenant_rows(app_engine, world):
    db = session_factory(app_engine)()
    try:
        for table in (
            "institutions",
            "ethics_committees",
            "appointments",
            "studies",
            "role_assignments",
            "review_assignments",
            "conflict_declarations",
            "institution_memberships",
            "governance_audit_trail",
        ):
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
    finally:
        db.close()


def test_tenant_context_isolates_institutions(app_engine, world):
    db = session_factory(app_engine)()
    try:
        set_tenant_context(db, TenantContext(user_id=world.users["admin_a"].id, tenant_ids=(world.institutions["A"],)))
        insts = set(db.execute(text("SELECT id FROM institutions")).scalars())
        assert world.institutions["A"] in insts and world.institutions["B"] not in insts
        assert db.execute(text("SELECT count(*) FROM studies WHERE id=:s"), {"s": world.studies["B1"]}).scalar() == 0
        # Writes into another tenant are rejected by WITH CHECK.
        with pytest.raises(DBAPIError):
            db.execute(
                text("INSERT INTO institution_memberships (institution_id, user_id) VALUES (:i, :u)"),
                {"i": world.institutions["B"], "u": world.users["admin_a"].id},
            )
        db.rollback()
    finally:
        db.close()


def test_row_security_cannot_be_disabled_by_runtime_role(app_engine, world):
    with app_engine.connect() as c:
        c.execute(text("SET row_security = off"))
        with pytest.raises(DBAPIError, match="row-level security"):
            c.execute(text("SELECT count(*) FROM appointments"))


def test_runtime_role_cannot_alter_policies_or_reference_data(app_engine):
    for stmt in (
        "ALTER TABLE appointments DISABLE ROW LEVEL SECURITY",
        "INSERT INTO role_permissions VALUES ('researcher', 'study.vote.cast')",
        "UPDATE roles SET requires_mfa = false",
        "DELETE FROM users",
        "SET ROLE ethiclens",
    ):
        with app_engine.connect() as c, pytest.raises(DBAPIError):
            c.execute(text(stmt))


def test_no_tenant_context_leaks_across_pooled_connections(db_settings, world):
    eng = make_engine(db_settings.database_url, pool_size=1, max_overflow=0)
    factory = session_factory(eng)
    try:
        a = factory()
        set_tenant_context(a, TenantContext(user_id=world.users["admin_a"].id, tenant_ids=(world.institutions["A"],)))
        assert a.execute(text("SELECT count(*) FROM institutions")).scalar() == 1
        a.commit()
        a.close()
        b = factory()  # same physical connection (pool_size=1)
        assert b.execute(text("SELECT count(*) FROM institutions")).scalar() == 0
        assert (b.execute(text("SELECT current_setting('ethiclens.tenant_ids', true)")).scalar() or "") in ("", "{}")
        b.close()
        # Raw connection reuse outside the ORM session: transaction-local settings are gone.
        with eng.connect() as c:
            assert c.execute(text("SELECT coalesce(current_setting('ethiclens.user_id', true), '')")).scalar() == ""
    finally:
        eng.dispose()


def test_composite_foreign_keys_block_cross_tenant_references(owner_db, world):
    with pytest.raises(DBAPIError):
        owner_db.execute(
            text(
                "INSERT INTO appointments (institution_id, committee_id, user_id, category, affiliated, "
                "appointing_authority, letter_reference, start_date, recorded_by) VALUES "
                "(:a, :cb, :u, 'lay_person', false, 'Synthetic', 'SYN/XT/1', current_date, :r)"
            ),
            {
                "a": world.institutions["A"],
                "cb": world.committees["B"],
                "u": world.users["member2_a"].id,
                "r": world.users["hoi_a"].id,
            },
        )
    owner_db.rollback()


def test_studies_fixture_is_synthetic_only(owner_db, world):
    with pytest.raises(DBAPIError):
        owner_db.execute(text("UPDATE studies SET is_synthetic=false WHERE id=:s"), {"s": world.studies["A1"]})
    owner_db.rollback()


# --- audit ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "stmt",
    [
        "UPDATE governance_audit_trail SET action='tampered'",
        "DELETE FROM governance_audit_trail",
        "TRUNCATE governance_audit_trail",
        "UPDATE security_log SET outcome='success'",
        "DELETE FROM security_log",
        "TRUNCATE security_log",
    ],
)
def test_audit_stores_are_append_only_even_for_owner(owner_engine, app_engine, world, stmt):
    for eng in (app_engine, owner_engine):
        with eng.connect() as c, pytest.raises(DBAPIError):
            c.execute(text(stmt))


def test_governance_and_security_logs_are_separate(as_user, owner_db, world):
    as_user("admin_a").get(f"/studies/{world.studies['A1']}")
    sec = owner_db.execute(text("SELECT record_class, count(*) FROM security_log GROUP BY 1")).all()
    gov = owner_db.execute(text("SELECT record_class, count(*) FROM governance_audit_trail GROUP BY 1")).all()
    assert {r[0] for r in sec} == {"RET-01"} and {r[0] for r in gov} == {"RET-12"}
    assert owner_db.execute(text("SELECT governance_audit_verify()")).scalar() is None


def test_hash_chain_detects_tampering():
    with disposable_database() as s:
        upgrade(s, "head")
        eng = make_engine(s.database_owner_url)
        try:
            db = session_factory(eng)()
            for i in range(3):
                audit.governance(db, action=f"synthetic.event.{i}", outcome="success", actor=None)
            db.commit()
            assert db.execute(text("SELECT governance_audit_verify()")).scalar() is None
            # Simulate a privileged attacker bypassing the triggers (superuser-only operation).
            db.execute(text("ALTER TABLE governance_audit_trail DISABLE TRIGGER trg_governance_audit_no_update"))
            db.execute(text("UPDATE governance_audit_trail SET action='rewritten' WHERE chain_seq=2"))
            db.execute(text("ALTER TABLE governance_audit_trail ENABLE TRIGGER trg_governance_audit_no_update"))
            db.commit()
            assert db.execute(text("SELECT governance_audit_verify()")).scalar() == 2
            db.close()
        finally:
            eng.dispose()


def test_audit_sanitizer_redacts_credentials():
    clean = audit.sanitize(
        {
            "password": "p",
            "nested": {"session_token": "t", "ok": 1},
            "totp_code": "123456",
            "recovery_codes": ["a"],
            "note": "x" * 5000,
        }
    )
    flat = json.dumps(clean)
    assert '"p"' not in flat and '"t"' not in flat and "123456" not in flat and len(flat) < 5000


def test_retention_interface_never_deletes(owner_db, world):
    early = audit.evaluate_disposal(owner_db, "RET-01", 100)
    assert early.permitted_by_policy is False
    later = audit.evaluate_disposal(owner_db, "RET-01", 5000)
    assert later.disposal_mechanism_enabled is False
    unresolved = audit.evaluate_disposal(owner_db, "RET-12", 100000)
    assert unresolved.permitted_by_policy is False
    with pytest.raises(DBAPIError):
        owner_db.execute(text("UPDATE record_classes SET automatic_disposal_enabled = true"))
    owner_db.rollback()


# --- migrations ------------------------------------------------------------------------------------------------
def test_fresh_upgrade_downgrade_roundtrip_and_model_parity():
    from alembic import command

    with disposable_database() as s:
        upgrade(s, "head")
        command.check(alembic_config(s))  # models == migrations
        downgrade(s, "0001_enable_pgvector")
        eng = make_engine(s.database_owner_url)
        with eng.connect() as c:
            tables = set(c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars())
            assert tables == {"alembic_version"}
            assert c.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'")).scalar()
        eng.dispose()
        upgrade(s, "head")


def test_upgrade_from_f1_baseline_preserves_extension():
    with disposable_database() as s:
        upgrade(s, "0001_enable_pgvector")
        upgrade(s, "head")
        eng = make_engine(s.database_owner_url)
        with eng.connect() as c:
            assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0006"
            assert c.execute(text("SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector")).scalar() == 1.0
            assert c.execute(text("SELECT count(*) FROM roles")).scalar() == 17  # F3 adds two knowledge roles
        eng.dispose()


# --- bootstrap, mail, logs ---------------------------------------------------------------------------------
def test_bootstrap_admin_is_explicit_single_use_and_passwordless(monkeypatch, capsys):
    from app import cli

    with disposable_database() as s:
        upgrade(s, "head")
        eng = make_engine(s.database_owner_url)
        sent = []
        monkeypatch.setattr(cli, "get_settings", lambda: s)
        monkeypatch.setattr(cli, "get_owner_engine", lambda: eng)
        monkeypatch.setattr(cli.mail, "send_activation", lambda *a: sent.append(a))
        try:
            assert (
                cli.main(["bootstrap-admin", "--email", "first.admin@example.test", "--name", "Synthetic First"]) == 0
            )
            out = capsys.readouterr().out
            assert len(sent) == 1 and sent[0][3] not in out  # activation token never printed
            with eng.connect() as c:
                row = c.execute(text("SELECT status, password_hash FROM users")).one()
                assert row == ("invited", None)  # no default password exists
            assert cli.main(["bootstrap-admin", "--email", "second@example.test", "--name", "Synthetic Second"]) == 3
        finally:
            eng.dispose()


def test_real_mail_goes_to_mailpit_only(db_settings):
    from app.modules.identity import mail as real_mail

    assert db_settings.smtp_host in ("127.0.0.1", "localhost", "::1", "mailpit")
    to = f"mailpit.check.{uuid.uuid4().hex[:8]}@example.test"
    real_mail.send_password_reset(db_settings, to, "Synthetic Person", "synthetic-token-value")
    with urllib.request.urlopen(f"{db_settings.mailpit_api_url}/api/v1/search?query=to:{to}", timeout=5) as r:
        found = json.load(r)
    assert found["messages_count"] >= 1


def test_logs_never_contain_credentials(api_factory, world, caplog):
    caplog.set_level(logging.DEBUG)
    u = world.users["chair_a"]
    a = api_factory()
    a.login(u)
    a.post("/auth/login", {"email": u.email, "password": "Wrong-" + u.password})
    a.post("/auth/password/forgot", {"email": u.email})
    text_out = caplog.text + "".join(str(getattr(r, "__dict__", "")) for r in caplog.records)
    for secret in (u.password, u.totp_secret, a.c.cookies.get("ethiclens_session"), a.c.cookies.get("ethiclens_csrf")):
        assert secret not in text_out
