"""Donation payment verification endpoint."""

from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from database import get_db
from services.payment_service import verify_payment_and_save
from services.email_service import email_service
from core.config import PUBLIC_BASE_URL
from utils.security import consume_rate_limit

import logging

logger = logging.getLogger(__name__)
router = APIRouter()


class PaymentVerificationData(BaseModel):
    razorpay_order_id: str = Field(..., min_length=5, max_length=100)
    razorpay_payment_id: str = Field(..., min_length=5, max_length=100)
    razorpay_signature: str = Field(..., min_length=20, max_length=500)
    donor_name: str = Field(..., min_length=1, max_length=255)
    donor_email: EmailStr


@router.post("/verify-payment")
def verify_payment(payment_data: PaymentVerificationData, request: Request, db: Session = Depends(get_db)):
    """Verify a donation against Razorpay's server-side order/payment records."""
    client_ip = request.client.host if request.client else "unknown"
    allowed, _ = consume_rate_limit(f"verify-payment:{client_ip}", max_attempts=20, window=600)
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many payment verification requests")
    try:
        result = verify_payment_and_save(payment_data.model_dump(), db)

        if result.get("status") == "success" and not result.get("duplicate"):
            try:
                safe_name = escape(payment_data.donor_name)
                safe_amount = f"{result['amount']:,.2f}"
                receipt_url = escape(PUBLIC_BASE_URL + result.get("receipt_url", "#"), quote=True)
                html_content = f"""
                <html><body style="font-family:Arial,sans-serif">
                    <h2>Thank You for Your Donation!</h2>
                    <p>Dear {safe_name},</p>
                    <p>We have successfully received your donation of <strong>₹{safe_amount}</strong>.</p>
                    <p><a href="{receipt_url}">Download Your Receipt</a></p>
                    <p>Shri Krishna Udhav Memorial Trust</p>
                </body></html>
                """
                if not email_service.send_email(str(payment_data.donor_email), "Donation Receipt - Thank You", html_content):
                    logger.error("Failed to send donation receipt email")
            except Exception:
                logger.exception("Donation receipt email failed")

        logger.info("Payment verification completed")
        return result
    except HTTPException:
        raise
    except Exception:
        logger.error("Unexpected payment verification failure")
        raise HTTPException(status_code=500, detail="Payment verification failed")
