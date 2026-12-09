"""F2: runtime database role, least-privilege grants, row-level security (tenant
isolation), append-only audit/security logs and the tamper-evident governance chain.

* Runtime role ``ethiclens_app``: LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE,
  not a table owner. Password comes from ETHICLENS_DB_APP_PASSWORD (never in this file).
  The role is cluster-wide and therefore NOT dropped on downgrade (other databases,
  e.g. disposable test databases, may use it); downgrade only revokes its grants.
* Tenant context is passed with transaction-local settings (set_config(..., true)):
  ethiclens.user_id, ethiclens.tenant_ids ('{uuid,...}'), ethiclens.platform ('on').
  Missing context => no rows (deny by default).
* No DELETE privilege on any table: history is preserved by status changes.
* governance_audit_trail / security_log: INSERT + SELECT only, and triggers reject
  UPDATE/DELETE/TRUNCATE for every role (including the owner, unless it disables the
  trigger - a documented limitation of local immutability).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""

from alembic import op

from app.core.config import get_settings

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

APP = "ethiclens_app"

TENANT_TABLES_RW = [
    "ethics_committees",
    "institution_memberships",
    "role_assignments",
    "appointments",
    "review_assignments",
    "conflict_declarations",
]
ALL_RLS = ["institutions", *TENANT_TABLES_RW, "studies", "governance_audit_trail"]

POLICIES = {
    "institutions": [
        "CREATE POLICY p_select ON institutions FOR SELECT USING (id = ANY(app_tenant_ids()) OR app_is_platform())",
        "CREATE POLICY p_insert ON institutions FOR INSERT WITH CHECK (app_is_platform())",
        "CREATE POLICY p_update ON institutions FOR UPDATE USING (app_is_platform()) WITH CHECK (app_is_platform())",
    ],
    "ethics_committees": [
        "CREATE POLICY p_select ON ethics_committees FOR SELECT USING (institution_id = ANY(app_tenant_ids()) OR app_is_platform())",
        "CREATE POLICY p_insert ON ethics_committees FOR INSERT WITH CHECK (institution_id = ANY(app_tenant_ids()))",
        "CREATE POLICY p_update ON ethics_committees FOR UPDATE USING (institution_id = ANY(app_tenant_ids())) "
        "WITH CHECK (institution_id = ANY(app_tenant_ids()))",
    ],
    "institution_memberships": [
        "CREATE POLICY p_select ON institution_memberships FOR SELECT USING "
        "(user_id = app_user_id() OR institution_id = ANY(app_tenant_ids()) OR app_is_platform())",
        "CREATE POLICY p_insert ON institution_memberships FOR INSERT WITH CHECK "
        "(institution_id = ANY(app_tenant_ids()) OR app_is_platform())",
        "CREATE POLICY p_update ON institution_memberships FOR UPDATE USING "
        "(institution_id = ANY(app_tenant_ids()) OR app_is_platform()) "
        "WITH CHECK (institution_id = ANY(app_tenant_ids()) OR app_is_platform())",
    ],
    # Platform context may only touch platform roles and the two platform-granted
    # institutional roles; tenant context can never create a platform-wide role.
    "role_assignments": [
        "CREATE POLICY p_select ON role_assignments FOR SELECT USING (user_id = app_user_id() "
        "OR institution_id = ANY(app_tenant_ids()) OR (app_is_platform() AND (institution_id IS NULL "
        "OR role_key IN ('institution_admin','head_of_institution'))))",
        "CREATE POLICY p_insert ON role_assignments FOR INSERT WITH CHECK (institution_id = ANY(app_tenant_ids()) "
        "OR (app_is_platform() AND (institution_id IS NULL OR role_key IN ('institution_admin','head_of_institution'))))",
        "CREATE POLICY p_update ON role_assignments FOR UPDATE USING (institution_id = ANY(app_tenant_ids()) "
        "OR (app_is_platform() AND (institution_id IS NULL OR role_key IN ('institution_admin','head_of_institution')))) "
        "WITH CHECK (institution_id = ANY(app_tenant_ids()) "
        "OR (app_is_platform() AND (institution_id IS NULL OR role_key IN ('institution_admin','head_of_institution'))))",
    ],
    # Confidential EC data: no platform bypass at all.
    "appointments": [
        "CREATE POLICY p_select ON appointments FOR SELECT USING (user_id = app_user_id() OR institution_id = ANY(app_tenant_ids()))",
        "CREATE POLICY p_insert ON appointments FOR INSERT WITH CHECK (institution_id = ANY(app_tenant_ids()))",
        "CREATE POLICY p_update ON appointments FOR UPDATE USING (institution_id = ANY(app_tenant_ids())) "
        "WITH CHECK (institution_id = ANY(app_tenant_ids()))",
    ],
    "studies": [
        "CREATE POLICY p_select ON studies FOR SELECT USING (institution_id = ANY(app_tenant_ids()))",
    ],
    "review_assignments": [
        "CREATE POLICY p_select ON review_assignments FOR SELECT USING (user_id = app_user_id() OR institution_id = ANY(app_tenant_ids()))",
        "CREATE POLICY p_insert ON review_assignments FOR INSERT WITH CHECK (institution_id = ANY(app_tenant_ids()))",
        "CREATE POLICY p_update ON review_assignments FOR UPDATE USING (institution_id = ANY(app_tenant_ids())) "
        "WITH CHECK (institution_id = ANY(app_tenant_ids()))",
    ],
    "conflict_declarations": [
        "CREATE POLICY p_select ON conflict_declarations FOR SELECT USING (user_id = app_user_id() OR institution_id = ANY(app_tenant_ids()))",
        "CREATE POLICY p_insert ON conflict_declarations FOR INSERT WITH CHECK (institution_id = ANY(app_tenant_ids()))",
    ],
    # Anyone in the app may append (denials can concern other tenants); reads are scoped.
    "governance_audit_trail": [
        "CREATE POLICY p_select ON governance_audit_trail FOR SELECT USING "
        "(institution_id = ANY(app_tenant_ids()) OR (institution_id IS NULL AND app_is_platform()))",
        "CREATE POLICY p_insert ON governance_audit_trail FOR INSERT WITH CHECK (true)",
    ],
}

GRANTS = [
    f"GRANT USAGE ON SCHEMA public TO {APP}",
    f"GRANT SELECT ON roles, permissions, role_permissions, record_classes, alembic_version TO {APP}",
    f"GRANT SELECT, INSERT, UPDATE ON users, user_sessions, mfa_enrollments, mfa_recovery_codes, account_tokens TO {APP}",
    f"GRANT SELECT, INSERT, UPDATE ON institutions, ethics_committees, institution_memberships, role_assignments, "
    f"appointments, review_assignments TO {APP}",
    f"GRANT SELECT ON studies TO {APP}",
    f"GRANT SELECT, INSERT ON conflict_declarations, governance_audit_trail, security_log TO {APP}",
    f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {APP}",
]

FUNCTIONS = r"""
CREATE OR REPLACE FUNCTION app_tenant_ids() RETURNS uuid[] LANGUAGE sql STABLE AS $$
  SELECT coalesce(nullif(current_setting('ethiclens.tenant_ids', true), '')::uuid[], '{}'::uuid[])
$$;
CREATE OR REPLACE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('ethiclens.user_id', true), '')::uuid
$$;
CREATE OR REPLACE FUNCTION app_is_platform() RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('ethiclens.platform', true), '') = 'on'
$$;

CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'append-only table %: % is not permitted', TG_TABLE_NAME, TG_OP
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE OR REPLACE FUNCTION audit_entry_digest(prev bytea, e governance_audit_trail) RETURNS bytea
LANGUAGE sql IMMUTABLE AS $$
  SELECT sha256(coalesce(prev, '\x'::bytea) || convert_to(concat_ws('|',
    e.chain_seq, to_char(e.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
    e.correlation_id, e.actor_user_id, array_to_string(e.actor_roles, ','), e.action, e.outcome,
    e.institution_id, e.committee_id, e.object_type, e.object_id, e.details::text, e.record_class), 'UTF8'))
$$;

-- Runs as the owner so the chain head is visible regardless of the caller's RLS scope.
CREATE OR REPLACE FUNCTION governance_audit_append() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE head record;
BEGIN
  PERFORM pg_advisory_xact_lock(727274001);
  SELECT chain_seq, entry_hash INTO head FROM public.governance_audit_trail
   WHERE chain_seq IS NOT NULL ORDER BY chain_seq DESC LIMIT 1;
  NEW.occurred_at := now();                -- server time, never client-supplied (DSEC-12)
  NEW.chain_seq := coalesce(head.chain_seq, 0) + 1;
  NEW.prev_hash := head.entry_hash;
  NEW.entry_hash := public.audit_entry_digest(head.entry_hash, NEW);
  RETURN NEW;
END $$;

-- Returns the first chain_seq whose stored hash/link does not verify, or NULL if intact.
CREATE OR REPLACE FUNCTION governance_audit_verify() RETURNS bigint
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE e public.governance_audit_trail; prev bytea := NULL; expected bigint := 1;
BEGIN
  FOR e IN SELECT * FROM public.governance_audit_trail ORDER BY chain_seq LOOP
    IF e.chain_seq <> expected OR e.prev_hash IS DISTINCT FROM prev
       OR e.entry_hash <> public.audit_entry_digest(prev, e) THEN
      RETURN e.chain_seq;
    END IF;
    prev := e.entry_hash; expected := expected + 1;
  END LOOP;
  RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION security_log_stamp() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.occurred_at := now();
  RETURN NEW;
END $$;
"""

TRIGGERS = r"""
CREATE TRIGGER trg_governance_audit_append BEFORE INSERT ON governance_audit_trail
  FOR EACH ROW EXECUTE FUNCTION governance_audit_append();
CREATE TRIGGER trg_governance_audit_no_update BEFORE UPDATE OR DELETE ON governance_audit_trail
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER trg_governance_audit_no_truncate BEFORE TRUNCATE ON governance_audit_trail
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER trg_security_log_stamp BEFORE INSERT ON security_log
  FOR EACH ROW EXECUTE FUNCTION security_log_stamp();
CREATE TRIGGER trg_security_log_no_update BEFORE UPDATE OR DELETE ON security_log
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER trg_security_log_no_truncate BEFORE TRUNCATE ON security_log
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER trg_record_classes_no_delete BEFORE DELETE ON record_classes
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
"""


def _ensure_role() -> None:
    pw = get_settings().db_app_password.get_secret_value()
    if len(pw) < 16:
        raise RuntimeError("ETHICLENS_DB_APP_PASSWORD missing/short: run scripts/setup.sh before migrating")
    conn = op.get_bind()
    exists = conn.exec_driver_sql("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP,)).scalar()
    verb = "ALTER" if exists else "CREATE"
    # %% escapes keep psycopg from treating format()'s %I / %L as bind placeholders.
    sql = (
        "SELECT format('" + verb + " ROLE %%I WITH LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
        "NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD %%L', %s::text, %s::text)"
    )
    stmt = conn.exec_driver_sql(sql, (APP, pw)).scalar()
    conn.exec_driver_sql(stmt)
    db = conn.exec_driver_sql("SELECT current_database()").scalar()
    conn.exec_driver_sql(f'GRANT CONNECT, TEMPORARY ON DATABASE "{db}" TO {APP}')


def upgrade() -> None:
    _ensure_role()
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC")
    for g in GRANTS:
        op.execute(g)
    op.execute(FUNCTIONS)
    op.execute(
        f"REVOKE ALL ON FUNCTION governance_audit_verify() FROM PUBLIC; GRANT EXECUTE ON FUNCTION governance_audit_verify() TO {APP}"
    )
    op.execute(TRIGGERS)
    for table in ALL_RLS:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        for stmt in POLICIES[table]:
            op.execute(stmt)


def downgrade() -> None:
    for table in ALL_RLS:
        for name in ("p_select", "p_insert", "p_update"):
            op.execute(f"DROP POLICY IF EXISTS {name} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    for trg, table in [
        ("trg_governance_audit_append", "governance_audit_trail"),
        ("trg_governance_audit_no_update", "governance_audit_trail"),
        ("trg_governance_audit_no_truncate", "governance_audit_trail"),
        ("trg_security_log_stamp", "security_log"),
        ("trg_security_log_no_update", "security_log"),
        ("trg_security_log_no_truncate", "security_log"),
        ("trg_record_classes_no_delete", "record_classes"),
    ]:
        op.execute(f"DROP TRIGGER IF EXISTS {trg} ON {table}")
    for fn in (
        "governance_audit_verify()",
        "governance_audit_append()",
        "audit_entry_digest(bytea, governance_audit_trail)",
        "security_log_stamp()",
        "forbid_mutation()",
        "app_is_platform()",
        "app_user_id()",
        "app_tenant_ids()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {APP}")
