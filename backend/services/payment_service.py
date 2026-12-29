"""Payment service for server-verified Razorpay donations."""

from datetime import datetime, timezone
import secrets

try:
    import razorpay
    from razorpay.exceptions import BadSignatureError
except ImportError:
    razorpay = None
    BadSignatureError = Exception

from fastapi import HTTPException
from models import Donation
from services.receipt_service import generate_receipt
from core.config import RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET

if razorpay and RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
    razorpay_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))
else:
    razorpay_client = None


def create_razorpay_order(amount: int):
    """Create an INR order; amount is specified in whole rupees."""
    if not razorpay_client:
        raise HTTPException(status_code=503, detail="Payment service unavailable")
    if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= 1000000:
        raise HTTPException(status_code=400, detail="Invalid donation amount")

    order_data = {
        "amount": amount * 100,
        "currency": "INR",
        "receipt": f"trust_{secrets.token_hex(12)}",
        "payment_capture": 1,
    }
    order = razorpay_client.order.create(data=order_data)
    return {
        "order_id": order["id"],
        "amount": order["amount"],
        "currency": order["currency"],
    }


def verify_payment_and_save(data, db):
    """Verify signature and fetch payment facts directly from Razorpay."""
    if not razorpay_client:
        raise HTTPException(status_code=503, detail="Payment service unavailable")

    required = ("razorpay_order_id", "razorpay_payment_id", "razorpay_signature")
    if any(not data.get(key) for key in required):
        raise HTTPException(status_code=400, detail="Missing payment verification data")

    try:
        razorpay_client.utility.verify_payment_signature({
            "razorpay_order_id": data["razorpay_order_id"],
            "razorpay_payment_id": data["razorpay_payment_id"],
            "razorpay_signature": data["razorpay_signature"],
        })
        order = razorpay_client.order.fetch(data["razorpay_order_id"])
        payment = razorpay_client.payment.fetch(data["razorpay_payment_id"])
    except BadSignatureError:
        raise HTTPException(status_code=400, detail="Payment signature verification failed")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to verify payment with payment provider")

    if payment.get("order_id") != data["razorpay_order_id"]:
        raise HTTPException(status_code=400, detail="Payment does not belong to this order")
    if order.get("currency") != "INR" or payment.get("currency") != "INR":
        raise HTTPException(status_code=400, detail="Unexpected payment currency")
    if payment.get("status") != "captured":
        raise HTTPException(status_code=400, detail="Payment has not been captured")
    try:
        payment_amount = int(payment.get("amount", -1))
        order_amount = int(order.get("amount", -2))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid payment amount returned by provider")
    if payment_amount <= 0 or payment_amount != order_amount:
        raise HTTPException(status_code=400, detail="Payment amount does not match the order")

    payment_id = data["razorpay_payment_id"]
    existing = db.query(Donation).filter(Donation.transaction_id == payment_id).first()
    if existing:
        if existing.payment_status != "paid":
            raise HTTPException(status_code=409, detail="Payment record requires reconciliation")
        if not existing.receipt_token:
            _, receipt_url = generate_receipt(existing, db)
        else:
            receipt_url = f"/receipts/{existing.receipt_token}"
        return {
            "status": "success",
            "receipt_url": receipt_url,
            "amount": existing.amount,
            "duplicate": True,
        }

    donor_name = (data.get("donor_name") or "").strip()[:255]
    donor_email = (data.get("donor_email") or "").strip()[:255]
    if not donor_name or not donor_email:
        raise HTTPException(status_code=400, detail="Donor name and email are required")

    donation = Donation(
        donor_name=donor_name,
        donor_email=donor_email,
        amount=payment_amount / 100,
        transaction_id=payment_id,
        payment_status="paid",
        purpose="General Donation",
    )
    try:
        db.add(donation)
        db.commit()
        db.refresh(donation)
        receipt_no, receipt_url = generate_receipt(donation, db)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Verified payment could not be recorded; contact support")

    return {
        "status": "success",
        "receipt": receipt_no,
        "receipt_url": receipt_url,
        "amount": donation.amount,
        "duplicate": False,
    }
