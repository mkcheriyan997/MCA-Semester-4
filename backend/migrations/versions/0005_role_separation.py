"""F2: database-enforced role separation (FR-IAM-01): Head of Institution may not hold
an active/suspended EC appointment in the same institution, whichever record comes first.

``ec_role_conflict(user, institution)`` is SECURITY DEFINER and returns only a boolean, so
callers whose RLS scope hides the other table (e.g. platform onboarding cannot see
confidential appointments) still get a correct answer without seeing any rows.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SQL = r"""
CREATE OR REPLACE FUNCTION ec_role_conflict(p_user uuid, p_institution uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT EXISTS (SELECT 1 FROM public.appointments a WHERE a.user_id = p_user AND a.institution_id = p_institution
                   AND a.status IN ('active','suspended'))
     AND EXISTS (SELECT 1 FROM public.role_assignments r WHERE r.user_id = p_user AND r.institution_id = p_institution
                   AND r.role_key = 'head_of_institution' AND r.status = 'active')
$$;
CREATE OR REPLACE FUNCTION hoi_would_conflict(p_user uuid, p_institution uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT EXISTS (SELECT 1 FROM public.appointments a WHERE a.user_id = p_user AND a.institution_id = p_institution
                   AND a.status IN ('active','suspended'))
$$;
CREATE OR REPLACE FUNCTION appointment_would_conflict(p_user uuid, p_institution uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT EXISTS (SELECT 1 FROM public.role_assignments r WHERE r.user_id = p_user AND r.institution_id = p_institution
                   AND r.role_key = 'head_of_institution' AND r.status = 'active')
$$;
CREATE OR REPLACE FUNCTION enforce_role_separation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF public.ec_role_conflict(NEW.user_id, NEW.institution_id) THEN
    RAISE EXCEPTION 'FR-IAM-01: Head of Institution cannot hold an EC appointment' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER trg_role_separation_ra AFTER INSERT OR UPDATE ON role_assignments
  DEFERRABLE INITIALLY IMMEDIATE FOR EACH ROW EXECUTE FUNCTION enforce_role_separation();
CREATE CONSTRAINT TRIGGER trg_role_separation_ap AFTER INSERT OR UPDATE ON appointments
  DEFERRABLE INITIALLY IMMEDIATE FOR EACH ROW EXECUTE FUNCTION enforce_role_separation();
REVOKE ALL ON FUNCTION ec_role_conflict(uuid, uuid), hoi_would_conflict(uuid, uuid),
  appointment_would_conflict(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ec_role_conflict(uuid, uuid), hoi_would_conflict(uuid, uuid),
  appointment_would_conflict(uuid, uuid) TO ethiclens_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_role_separation_ra ON role_assignments")
    op.execute("DROP TRIGGER IF EXISTS trg_role_separation_ap ON appointments")
    for fn in ("enforce_role_separation()", "appointment_would_conflict(uuid, uuid)", "hoi_would_conflict(uuid, uuid)",
               "ec_role_conflict(uuid, uuid)"):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
