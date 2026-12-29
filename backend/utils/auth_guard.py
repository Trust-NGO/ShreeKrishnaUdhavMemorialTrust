from fastapi import Request, HTTPException
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def admin_required(request: Request):
    """Require a valid authenticated admin session."""
    if not request.session.get("admin") or not request.session.get("admin_id"):
        raise HTTPException(status_code=401, detail="Not authorized")
    return True


def hash_password(password: str) -> str:
    """Hash a password without silently truncating bcrypt input."""
    password = str(password)
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes")
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        plain_password = str(plain_password)
        if len(plain_password.encode("utf-8")) > 72:
            return False
        return pwd_context.verify(plain_password, hashed_password)
    except Exception:
        return False
