import os
import secrets
from database import SessionLocal
from models import AdminUser
from utils.auth_guard import hash_password
from core.config import ENVIRONMENT
from utils.security import validate_password


def create_admin():
    db = SessionLocal()

    try:
        # 🔐 Get from environment (safe for production)
        username = os.getenv("ADMIN_USERNAME", "admin")
        password = os.getenv("ADMIN_PASSWORD")
        
        if not password:
            if ENVIRONMENT == "production":
                raise ValueError("ADMIN_PASSWORD must be set in production!")
            # For dev/testing only - generate secure random password
            password = secrets.token_urlsafe(16) + "!Aa1"
            print(f"Temporary development admin password: {password}")

        # Check if admin already exists
        existing = db.query(AdminUser).filter(
            AdminUser.username == username
        ).first()

        if existing:
            print("⚠ Admin already exists")
            return

        is_valid, reason = validate_password(password)
        if not is_valid:
            raise ValueError(f"ADMIN_PASSWORD does not meet the required password policy: {reason}")

        # Hash password safely
        hashed_password = hash_password(password)

        # Create admin user
        admin = AdminUser(
            username=username,
            password=hashed_password
        )

        db.add(admin)
        db.commit()

        print("✅ Admin created successfully")
        print("Admin username configured:", username)

    finally:
        db.close()


# Run manually (optional)
if __name__ == "__main__":
    create_admin()