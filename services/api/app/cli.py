"""Operational CLI:
    python -m app.cli seed
    python -m app.cli create-admin EMAIL
    python -m app.cli grant-credits ORG_SLUG N
    python -m app.cli seed-demo EMAIL          (demo models in that user's Model Library; idempotent)
    python -m app.cli restore-backup STORAGE_KEY TARGET_DATABASE_URL --confirm
        Decrypts a backup made by the nightly/admin backup task (backups/*.dump.gz.enc, Fernet + gzip) and
        pg_restore's it into TARGET_DATABASE_URL (--clean --if-exists). Run `alembic upgrade head` afterwards.
"""
import getpass
import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password, validate_password_strength
from app.models import Organization, Role, User, UserSettings
from app.services.seed import seed


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd = argv[0]
    with SessionLocal() as db:
        if cmd == "seed":
            seed(db)
            print("seeded")
        elif cmd == "create-admin":
            email = argv[1].lower()
            pw = getpass.getpass("Password: ")
            validate_password_strength(pw)
            role = db.scalar(select(Role).where(Role.name == "admin"))
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                from app.api.auth import create_personal_org

                user = User(email=email, password_hash=hash_password(pw), full_name="Administrator", roles=[role],
                            settings=UserSettings(), is_platform_admin=True)
                db.add(user)
                db.flush()
                create_personal_org(db, user, plan="enterprise")
            else:
                user.password_hash = hash_password(pw)
                if role not in user.roles:
                    user.roles.append(role)
            db.commit()
            print(f"admin ready: {email}")
        elif cmd == "restore-backup":
            if "--confirm" not in argv:
                print("Refusing to restore without --confirm (target database objects will be replaced)")
                return 2
            import gzip
            import os
            import subprocess
            import tempfile

            from app.core.security import _fernet
            from app.core.storage import get_storage

            key, target = argv[1], argv[2].replace("+psycopg", "")
            payload = gzip.decompress(_fernet().decrypt(get_storage().get(key)))
            with tempfile.TemporaryDirectory() as tmp:
                dump = os.path.join(tmp, "restore.dump")
                with open(dump, "wb") as f:
                    f.write(payload)
                subprocess.run(["pg_restore", "--clean", "--if-exists", "--no-owner", f"--dbname={target}", dump],
                               check=True)
            print(f"restored {key} ({len(payload)} bytes) into target database")
        elif cmd == "seed-demo":
            from app.demo import seed_demo

            created = seed_demo(db, argv[1])
            print("demo models created:", ", ".join(created) if created else "none (already present)")
        elif cmd == "grant-credits":
            org = db.scalar(select(Organization).where(Organization.slug == argv[1]))
            org.credit_balance += int(argv[2])
            db.commit()
            print(f"{org.name}: {org.credit_balance} credits")
        else:
            print(__doc__)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
