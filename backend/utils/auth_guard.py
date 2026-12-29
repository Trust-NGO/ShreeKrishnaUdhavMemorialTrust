import bcrypt
from fastapi import Request, HTTPException


def admin_required(request: Request):
    """Require a valid authenticated admin session."""
    if not request.session.get("admin") or not request.session.get("admin_id"):
        raise HTTPException(status_code=401, detail="Not authorized")
    return True


def hash_password(password: str) -> str:
    """Hash a password with bcrypt without silently truncating its input."""
    password = str(password)
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes")
    return bcrypt.hashpw(encoded, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        encoded = str(plain_password).encode("utf-8")
        if len(encoded) > 72:
            return False
        return bcrypt.checkpw(encoded, hashed_password.encode("utf-8"))
    except (ValueError, TypeError, UnicodeError):
        return False
