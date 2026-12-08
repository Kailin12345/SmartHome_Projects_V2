"""Create or promote the first platform administrator from environment secrets."""
import os
import sys

from sqlalchemy import select

from app.api.v1.auth import _password_hash
from app.db.session import SessionLocal
from app.models.auth import Role, User, UserRole


def main() -> int:
    email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not email or "@" not in email or len(password) < 12:
        print("Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD (12+ chars).", file=sys.stderr)
        return 2

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                auth_subject=f"local:{email}", email=email,
                display_name=email.split("@", 1)[0], password_hash=_password_hash(password),
                status="active",
            )
            db.add(user)
            db.flush()
        else:
            user.password_hash = _password_hash(password)
            user.status = "active"
        for name in ("Admin", "Manager", "Staff"):
            role = db.scalar(select(Role).where(Role.module == "platform", Role.name == name))
            if role is None:
                role = Role(module="platform", name=name, is_system=True)
                db.add(role)
                db.flush()
            if name == "Admin" and db.get(UserRole, (user.id, role.id)) is None:
                db.add(UserRole(user_id=user.id, role_id=role.id, role_module="platform"))
        for name in ("Manager", "Staff"):
            if db.scalar(select(Role.id).where(Role.module == "warehouse", Role.name == name)) is None:
                db.add(Role(module="warehouse", name=name, is_system=True))
        db.commit()
    print(f"Platform administrator provisioned: {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
