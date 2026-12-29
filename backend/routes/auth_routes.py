from utils.auth_guard import verify_password, hash_password
from fastapi import APIRouter, Request, Form, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from utils.security import check_rate_limit, consume_rate_limit, record_failed_attempt, clear_attempts, generate_reset_token, validate_reset_token, consume_reset_token, validate_email, validate_password

from database import get_db
from models import AdminUser
from fastapi.templating import Jinja2Templates
import logging
import os
from core.config import PUBLIC_BASE_URL

logger = logging.getLogger(__name__)

# Get absolute path to templates directory
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_DIR = os.path.join(BACKEND_DIR, "templates")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

router = APIRouter()


@router.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(request, "admin/login.html", {"request": request})


@router.post("/login")
def login(
    request: Request,
    username: str = Form(..., min_length=1, max_length=255),
    password: str = Form(..., min_length=1, max_length=72),
    db: Session = Depends(get_db)
):
    """Admin login with rate limiting"""
    
    # ================= RATE LIMITING =================
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{username.strip().lower()}:{client_ip}"
    ip_key = f"login-ip:{client_ip}"
    account_key = f"login-account:{username.strip().lower()}"
    ip_allowed, _ = check_rate_limit(ip_key, max_attempts=20, window=600)
    account_allowed, _ = check_rate_limit(account_key, max_attempts=10, window=600)
    is_allowed, message = check_rate_limit(rate_key)
    if not ip_allowed or not account_allowed or not is_allowed:
        logger.warning("Admin login rate limit exceeded")
        return templates.TemplateResponse(request, "admin/login.html", {
            "request": request,
            "error": "Too many login attempts. Please try again later."
        }, status_code=429)

    logger.info("Admin login attempt")

    user = db.query(AdminUser).filter(AdminUser.username == username).first()

    # ❌ INVALID LOGIN
    if not user or not verify_password(password, user.password):
        record_failed_attempt(rate_key)
        record_failed_attempt(ip_key, window=600)
        record_failed_attempt(account_key, window=600)
        logger.warning("Admin login credentials rejected")
        return templates.TemplateResponse(request, "admin/login.html", {
            "request": request,
            "error": "Invalid credentials"
        })

    # ✅ SUCCESS LOGIN
    clear_attempts(rate_key)
    clear_attempts(ip_key)
    clear_attempts(account_key)
    request.session.clear()
    request.session["admin"] = user.username
    request.session["admin_id"] = user.id
    request.session["admin_role"] = user.role
    logger.info("Admin login successful for user ID %s", user.id)

    return RedirectResponse(url="/admin/dashboard", status_code=302)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    logger.info("Admin logout completed")
    return RedirectResponse(url="/admin/login", status_code=302)


# ================= PASSWORD RESET =================

@router.get("/forgot-password")
def forgot_password_page(request: Request):
    """Forgot password page"""
    return templates.TemplateResponse(request, "admin/forgot_password.html", {"request": request})


@router.post("/forgot-password")
def forgot_password(
    request: Request,
    email: str = Form(..., min_length=3, max_length=255),
    db: Session = Depends(get_db)
):
    """Send password reset email"""
    
    # Throttle reset requests by account and source IP.
    client_ip = request.client.host if request.client else "unknown"
    allowed, _ = consume_rate_limit(f"reset:{email.strip().lower()}:{client_ip}", max_attempts=3, window=600)
    if not allowed:
        return templates.TemplateResponse(request, "admin/forgot_password.html", {
            "request": request,
            "message": "If the account exists, reset instructions will be sent to its registered email."
        }, status_code=200)

    # Validate email format
    is_valid, msg = validate_email(email)
    if not is_valid:
        return templates.TemplateResponse(request, "admin/forgot_password.html", {
            "request": request,
            "error": "Invalid email format"
        })
    
    # Find user
    user = db.query(AdminUser).filter(AdminUser.username == email).first()
    
    if not user:
        # Don't reveal if user exists (security best practice)
        logger.info("Password reset requested for an unknown account")
        return templates.TemplateResponse(request, "admin/forgot_password.html", {
            "request": request,
            "message": "If the account exists, reset instructions will be sent to its registered email."
        })
    
    # Generate reset token
    token = generate_reset_token(user.id, user.username, db)
    reset_url = f"{PUBLIC_BASE_URL}/admin/reset-password?token={token}"
    
    # Send email
    from services.email_service import email_service
    subject = "Password Reset Request"
    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif;">
        <div style="max-width: 600px; margin: 0 auto;">
            <h2>Password Reset Request</h2>
            <p>Click the link below to reset your password:</p>
            <p><a href="{reset_url}" style="background-color: #007bff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">{reset_url}</a></p>
            <p style="color: #666; font-size: 12px;">This link will expire in 1 hour.</p>
        </div>
    </body>
    </html>
    """
    
    success = email_service.send_email(user.username, subject, html)
    
    if not success:
        consume_reset_token(token, db)
        db.commit()
        logger.error("Failed to send password reset email")
        return templates.TemplateResponse(request, "admin/forgot_password.html", {
            "request": request,
            "message": "If the account exists, reset instructions will be sent to its registered email."
        })
    
    logger.info("Password reset token generated for admin user ID %s", user.id)
    
    return templates.TemplateResponse(request, "admin/forgot_password.html", {
        "request": request,
        "message": "If the account exists, reset instructions will be sent to its registered email."
    })


@router.get("/reset-password")
def reset_password_page(request: Request, token: str = None, db: Session = Depends(get_db)):
    """Reset password page"""
    if not token:
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": "Invalid reset link"
        })
    
    # Validate token
    is_valid, msg, user_id = validate_reset_token(token, db)
    if not is_valid:
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": msg
        })
    
    return templates.TemplateResponse(request, "admin/reset_password.html", {
        "request": request,
        "token": token
    })


@router.post("/reset-password")
def reset_password(
    request: Request,
    token: str = Form(..., min_length=20, max_length=256),
    new_password: str = Form(..., min_length=8, max_length=72),
    confirm_password: str = Form(..., min_length=8, max_length=72),
    db: Session = Depends(get_db)
):
    """Reset password with new password"""
    
    # Validate passwords match
    if new_password != confirm_password:
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": "Passwords do not match",
            "token": token
        })
    
    # Validate password strength
    is_valid, msg = validate_password(new_password)
    if not is_valid:
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": msg,
            "token": token
        })
    
    # Validate token
    is_valid, msg, user_id = validate_reset_token(token, db)
    if not is_valid:
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": msg,
            "token": token
        })
    
    # Update password
    user = db.query(AdminUser).filter(AdminUser.id == user_id).first()
    if not user:
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": "User not found",
            "token": token
        })
    
    # Atomically consume the token in the same transaction as the password change.
    if not consume_reset_token(token, db):
        db.rollback()
        return templates.TemplateResponse(request, "admin/reset_password.html", {
            "request": request,
            "error": "Invalid or expired token",
            "token": token
        })
    user.password = hash_password(new_password)
    db.commit()
    
    logger.info("Password reset successful for admin user ID %s", user.id)
    
    return templates.TemplateResponse(request, "admin/reset_password.html", {
        "request": request,
        "message": "Password has been reset successfully. You can now login with your new password.",
        "redirect_url": "/admin/login"
    })
