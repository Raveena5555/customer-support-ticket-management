"""Set the existing admin's password to ADMIN_PASSWORD from .env.

Usage: python -m scripts.set_admin_password
"""
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import User
from app.security import hash_password


def main() -> None:
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == settings.admin_email))
        if not admin:
            raise SystemExit("No admin account yet. Start the app once to create it.")
        admin.hashed_password = hash_password(settings.admin_password)
        db.commit()
    print(f"Password updated for {settings.admin_email}")


if __name__ == "__main__":
    main()
