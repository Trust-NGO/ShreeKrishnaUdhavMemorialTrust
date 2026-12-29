"""Security utilities for rate limiting, CSRF protection, and password reset"""

from datetime import datetime, timedelta
from typing import Dict, Tuple
import secrets
import hashlib
import logging
from threading import RLock

logger = logging.getLogger(__name__)

# ================= RATE LIMITING =================
login_attempts: Dict[str, list] = {}
_rate_limit_lock = RLock()
_MAX_RATE_LIMIT_KEYS = 5000
MAX_LOGIN_ATTEMPTS = 5
LOGIN_ATTEMPT_WINDOW = 300  # 5 minutes in seconds


def _prune_rate_limit_store(now: datetime) -> None:
    """Bound memory use by dropping stale identifiers during high-cardinality traffic."""
    if len(login_attempts) <= _MAX_RATE_LIMIT_KEYS:
        return
    cutoff = now - timedelta(seconds=3600)
    for key, timestamps in list(login_attempts.items()):
        fresh = [timestamp for timestamp in timestamps if timestamp >= cutoff]
        if fresh:
            login_attempts[key] = fresh
        else:
            login_attempts.pop(key, None)


def check_rate_limit(identifier: str, max_attempts: int = MAX_LOGIN_ATTEMPTS, window: int = LOGIN_ATTEMPT_WINDOW) -> Tuple[bool, str]:
    """Check whether an identifier is under its request limit."""
    with _rate_limit_lock:
        now = datetime.now()
        _prune_rate_limit_store(now)
        attempts = login_attempts.get(identifier, [])
        fresh = [timestamp for timestamp in attempts if (now - timestamp).total_seconds() < window]
        if fresh:
            login_attempts[identifier] = fresh
        else:
            login_attempts.pop(identifier, None)
        if len(fresh) >= max_attempts:
            return False, f"Too many attempts. Try again in {window // 60} minutes."
        return True, "OK"


def record_failed_attempt(identifier: str):
    """Record a failed login attempt."""
    with _rate_limit_lock:
        now = datetime.now()
        _prune_rate_limit_store(now)
        attempts = login_attempts.get(identifier, [])
        fresh = [timestamp for timestamp in attempts if (now - timestamp).total_seconds() < LOGIN_ATTEMPT_WINDOW]
        fresh.append(now)
        login_attempts[identifier] = fresh
    logger.warning("Failed authentication attempt")


def clear_attempts(identifier: str):
    """Clear attempts on successful login."""
    with _rate_limit_lock:
        login_attempts.pop(identifier, None)


def consume_rate_limit(identifier: str, max_attempts: int = 10, window: int = 600) -> Tuple[bool, str]:
    """Atomically check and count a request for an in-process rate limit."""
    with _rate_limit_lock:
        allowed, message = check_rate_limit(identifier, max_attempts=max_attempts, window=window)
        if allowed:
            now = datetime.now()
            login_attempts.setdefault(identifier, []).append(now)
        return allowed, message


# ================= PASSWORD RESET =================
RESET_TOKEN_EXPIRY = 3600  # 1 hour


def _reset_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_reset_token(user_id: int, user_email: str, db) -> str:
    """Create a one-time reset token; persist only its SHA-256 hash."""
    from models import PasswordResetToken

    cleanup_expired_tokens(db)
    token = secrets.token_urlsafe(32)
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user_id,
        PasswordResetToken.used.is_(False),
    ).update({"used": True}, synchronize_session=False)
    db.add(PasswordResetToken(
        user_id=user_id,
        token_hash=_reset_token_hash(token),
        created_at=datetime.utcnow(),
        used=False,
    ))
    db.commit()
    logger.info("Password reset token created for admin user %s", user_id)
    return token


def validate_reset_token(token: str, db) -> Tuple[bool, str, int]:
    """Validate a reset token using the persistent token store."""
    from models import PasswordResetToken

    if not token or len(token) > 256:
        return False, "Invalid or expired token", -1
    row = db.query(PasswordResetToken).filter(
        PasswordResetToken.token_hash == _reset_token_hash(token),
        PasswordResetToken.used.is_(False),
    ).first()
    if not row:
        return False, "Invalid or expired token", -1
    if (datetime.utcnow() - row.created_at).total_seconds() > RESET_TOKEN_EXPIRY:
        row.used = True
        db.commit()
        return False, "Token expired", -1
    return True, "Valid token", row.user_id


def consume_reset_token(token: str, db) -> bool:
    """Atomically mark a valid reset token used within the caller's transaction."""
    from models import PasswordResetToken

    if not token or len(token) > 256:
        return False
    cutoff = datetime.utcnow() - timedelta(seconds=RESET_TOKEN_EXPIRY)
    updated = db.query(PasswordResetToken).filter(
        PasswordResetToken.token_hash == _reset_token_hash(token),
        PasswordResetToken.used.is_(False),
        PasswordResetToken.created_at >= cutoff,
    ).update({"used": True}, synchronize_session=False)
    return updated == 1


def cleanup_expired_tokens(db):
    """Delete expired reset-token records."""
    from models import PasswordResetToken

    cutoff = datetime.utcnow() - timedelta(seconds=RESET_TOKEN_EXPIRY)
    deleted = db.query(PasswordResetToken).filter(
        PasswordResetToken.created_at < cutoff
    ).delete(synchronize_session=False)
    db.commit()
    if deleted:
        logger.info("Removed %s expired password reset tokens", deleted)


# ================= CSRF PROTECTION =================
def generate_csrf_token() -> str:
    """Generate a CSRF token"""
    return secrets.token_urlsafe(32)


def verify_csrf_token(token: str, session_token: str) -> bool:
    """Verify CSRF token matches session token"""
    return token == session_token


# ================= SESSION SECURITY =================
def get_session_config():
    """Get secure session configuration"""
    env = os.getenv("ENVIRONMENT", "development")
    return {
        "secure": env == "production",  # HTTPS only in production
        "httponly": True,  # No JavaScript access
        "samesite": "strict"  # CSRF protection
    }


# ================= INPUT VALIDATION =================
def validate_email(email: str) -> Tuple[bool, str]:
    """Validate email format"""
    import re
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    if not re.match(pattern, email):
        return False, "Invalid email format"
    return True, "Valid email"


def validate_password(password: str) -> Tuple[bool, str]:
    """Validate password strength"""
    if len(password) < 8:
        return False, "Password must be at least 8 characters"
    if len(password.encode("utf-8")) > 72:
        return False, "Password must not exceed 72 UTF-8 bytes"
    
    has_upper = any(c.isupper() for c in password)
    has_lower = any(c.islower() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_special = any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in password)
    
    if not (has_upper and has_lower and has_digit):
        return False, "Password must contain uppercase, lowercase, and numbers"
    if not has_special:
        return False, "Password must contain at least one special character"
    
    return True, "Valid password"


def validate_phone(phone: str) -> Tuple[bool, str]:
    """Validate phone number"""
    import re
    pattern = r'^[+]?[0-9]{7,15}$'
    if not re.match(pattern, phone.replace(" ", "").replace("-", "")):
        return False, "Invalid phone number format"
    return True, "Valid phone number"
