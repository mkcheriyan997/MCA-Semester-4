"""EthicLens administrative CLI (owner database role; run on the server host).

python -m app.cli bootstrap-admin --email EMAIL --name NAME
    Create the FIRST platform administrator explicitly. No password is generated or
    printed: the person receives a single-use activation link by email (Mailpit in dev)
    and sets their own password, then enrols TOTP at first sign-in. Refused if an active
    platform administrator already exists.
python -m app.cli seed-demo        (development only) synthetic demo institutions/users;
    random passwords written to the gitignored .run/demo-credentials.txt (mode 600).
python -m app.cli seed-e2e --out F (development/test only) synthetic Playwright fixtures
    with pre-enrolled TOTP secrets, written to F (mode 600; keep under .run/).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.config import REPO_ROOT, get_settings
from app.core.db import get_owner_engine
from app.core.security import normalize_email
from app.db.session import session_factory
from app.devtools.seed import Seeder
from app.modules.audit import service as audit
from app.modules.governance.models import RoleAssignment
from app.modules.identity import mail
from app.modules.identity import service as idsvc
from app.modules.identity.models import User


def _write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(content)
    os.chmod(path, 0o600)


def bootstrap_admin(email: str, name: str) -> int:
    s = get_settings()
    try:
        email_n = normalize_email(email)
    except ValueError:
        print("error: invalid email address", file=sys.stderr)
        return 2
    now = datetime.now().astimezone()
    db = session_factory(get_owner_engine())()
    try:
        existing = db.execute(
            select(RoleAssignment.id).where(
                RoleAssignment.role_key == "platform_admin", RoleAssignment.status == "active"
            )
        ).first()
        if existing:
            print(
                "refused: an active platform administrator already exists; use the application to manage access.",
                file=sys.stderr,
            )
            return 3
        if db.execute(select(User.id).where(User.email_normalized == email_n)).first():
            print("refused: an account with this email already exists.", file=sys.stderr)
            return 3
        user = User(
            id=uuid.uuid4(),
            email=email.strip(),
            email_normalized=email_n,
            full_name=name.strip(),
            status="invited",
            status_changed_at=now,
        )
        db.add(user)
        db.flush()
        db.add(RoleAssignment(user_id=user.id, role_key="platform_admin", valid_from=now, granted_by=None))
        token = idsvc.issue_account_token(db, s, user, "activation", now, timedelta(hours=s.activation_token_ttl_hours))
        audit.governance(
            db,
            action="platform_admin.bootstrapped",
            outcome="success",
            actor=audit.AuditActor(None, ("system:cli",)),
            object_type="user",
            object_id=user.id,
            details={"channel": "cli"},
        )
        audit.security(
            db, event_type="platform_admin.bootstrapped", outcome="success", user_id=user.id, details={"channel": "cli"}
        )
        db.commit()
    finally:
        db.close()
    mail.send_activation(s, user.email, user.full_name, token, None)
    print(
        f"Platform administrator invited. An activation link was sent to {user.email} "
        f"(development mail is captured by Mailpit at http://127.0.0.1:8025)."
    )
    return 0


def _seed(preenroll: bool, own_platform_admin: bool = False):
    s = get_settings()
    if s.environment not in ("development", "test"):
        print("refused: seeding is only permitted in development/test environments.", file=sys.stderr)
        return None, None
    db = session_factory(get_owner_engine())()
    try:
        has_admin = (
            db.execute(
                select(RoleAssignment.id).where(
                    RoleAssignment.role_key == "platform_admin", RoleAssignment.status == "active"
                )
            ).first()
            is not None
        )
        seeder = Seeder(db, s, preenroll_mfa=preenroll)
        world = seeder.build(with_platform_admin=own_platform_admin or not has_admin)
        audit.governance(
            db,
            action="dev.synthetic_seed",
            outcome="success",
            actor=audit.AuditActor(None, ("system:cli",)),
            details={"suffix": world.suffix, "preenrolled_mfa": preenroll},
        )
        db.commit()
        return s, world
    finally:
        db.close()


def seed_demo() -> int:
    s, world = _seed(preenroll=False)
    if world is None:
        return 3
    lines = [
        "# EthicLens SYNTHETIC demo credentials (development only; regenerate freely).",
        "# Staff accounts enrol TOTP at first sign-in. Do not reuse these passwords anywhere.",
        "",
    ]
    for u in world.users.values():
        lines.append(f"{u.key:16} {u.email:48} {u.password}")
    path = REPO_ROOT / ".run" / "demo-credentials.txt"
    _write_private(path, "\n".join(lines) + "\n")
    print(f"Synthetic demo data created (suffix {world.suffix}). Credentials: {path} (mode 600, gitignored).")
    return 0


def seed_e2e(out: str) -> int:
    path = Path(out).resolve()
    if REPO_ROOT / ".run" not in path.parents:
        print("refused: --out must be inside the gitignored .run/ directory.", file=sys.stderr)
        return 2
    s, world = _seed(preenroll=True, own_platform_admin=True)  # e2e needs its own synthetic admin
    if world is None:
        return 3
    _write_private(path, json.dumps(world.as_dict(), indent=2))
    print(f"E2E fixtures written to {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap-admin")
    b.add_argument("--email", required=True)
    b.add_argument("--name", required=True)
    sub.add_parser("seed-demo")
    e = sub.add_parser("seed-e2e")
    e.add_argument("--out", required=True)
    a = p.parse_args(argv)
    if a.cmd == "bootstrap-admin":
        return bootstrap_admin(a.email, a.name)
    if a.cmd == "seed-demo":
        return seed_demo()
    return seed_e2e(a.out)


if __name__ == "__main__":
    raise SystemExit(main())
