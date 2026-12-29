from utils.auth_guard import hash_password, verify_password
from utils.security import (
    check_rate_limit,
    clear_attempts,
    record_failed_attempt,
    validate_password,
)


def test_login_throttle_counts_failed_attempts_once():
    key = "unit-test-user:127.0.0.1"
    clear_attempts(key)
    for _ in range(4):
        assert check_rate_limit(key)[0] is True
        record_failed_attempt(key)
    assert check_rate_limit(key)[0] is True
    record_failed_attempt(key)
    assert check_rate_limit(key)[0] is False
    clear_attempts(key)


def test_password_policy_requires_complexity():
    assert validate_password("GoodPass1!")[0] is True
    assert validate_password("GoodPass1")[0] is False
    assert validate_password("weak")[0] is False


def test_bcrypt_does_not_silently_truncate_passwords():
    hashed = hash_password("A-Strong-Password-1!")
    assert verify_password("A-Strong-Password-1!", hashed) is True
    assert verify_password("A-Strong-Password-1!wrong", hashed) is False
    long_password = "A" * 70 + "€"
    assert verify_password(long_password, hashed) is False


def test_admin_guard_rejects_missing_session():
    import pytest
    from fastapi import HTTPException, Request
    from utils.auth_guard import admin_required

    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/admin/dashboard",
        "headers": [],
        "query_string": b"",
        "scheme": "https",
        "server": ("shrikrishnaudhavmemorialtrust.org", 443),
        "client": ("127.0.0.1", 12345),
        "session": {},
    })
    with pytest.raises(HTTPException) as error:
        admin_required(request)
    assert error.value.status_code == 401


def test_reset_tokens_are_hashed_persistent_and_one_time():
    from datetime import datetime
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from database import Base
    from models import PasswordResetToken
    from utils.security import generate_reset_token, validate_reset_token, consume_reset_token

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        token = generate_reset_token(123, "admin@example.org", session)
        row = session.query(PasswordResetToken).one()
        assert row.token_hash != token
        assert validate_reset_token(token, session) == (True, "Valid token", 123)
        assert consume_reset_token(token, session) is True
        session.commit()
        assert validate_reset_token(token, session)[0] is False
    finally:
        session.close()
        engine.dispose()


def test_payment_verification_uses_provider_amount_and_is_idempotent(monkeypatch):
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from fastapi import HTTPException
    from database import Base
    from models import Donation
    import services.payment_service as payment_service

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    class FakeUtility:
        def verify_payment_signature(self, payload):
            return None

    class FakeOrders:
        def fetch(self, order_id):
            return {"id": order_id, "amount": 12500, "currency": "INR"}

    class FakePayments:
        def fetch(self, payment_id):
            return {
                "id": payment_id,
                "order_id": "order_test_123",
                "amount": 12500,
                "currency": "INR",
                "status": "captured",
            }

    class FakeClient:
        utility = FakeUtility()
        order = FakeOrders()
        payment = FakePayments()

    monkeypatch.setattr(payment_service, "razorpay_client", FakeClient())
    monkeypatch.setattr(payment_service, "generate_receipt", lambda donation, db: ("R-1", "/receipts/token"))

    payload = {
        "razorpay_order_id": "order_test_123",
        "razorpay_payment_id": "pay_test_123",
        "razorpay_signature": "x" * 32,
        "donor_name": "Test Donor",
        "donor_email": "donor@example.org",
    }
    try:
        result = payment_service.verify_payment_and_save(payload, session)
        assert result["status"] == "success"
        assert result["amount"] == 125.0
        assert session.query(Donation).count() == 1

        duplicate = payment_service.verify_payment_and_save(payload, session)
        assert duplicate["duplicate"] is True
        assert session.query(Donation).count() == 1

        bad_payload = dict(payload, razorpay_payment_id="pay_other_123")
        class WrongAmountPayments:
            def fetch(self, payment_id):
                return {
                    "id": payment_id,
                    "order_id": "order_test_123",
                    "amount": 100,
                    "currency": "INR",
                    "status": "captured",
                }
        monkeypatch.setattr(FakeClient, "payment", WrongAmountPayments())
        with pytest.raises(HTTPException) as error:
            payment_service.verify_payment_and_save(bad_payload, session)
        assert error.value.status_code == 400
    finally:
        session.close()
        engine.dispose()


def test_upload_validator_rejects_fake_image_and_accepts_plain_text():
    from io import BytesIO
    from starlette.datastructures import UploadFile
    from routes.admin_routes import validate_file_upload

    valid_text = UploadFile(file=BytesIO(b"plain text"), filename="note.txt")
    invalid_image = UploadFile(file=BytesIO(b"not an image"), filename="image.png")
    assert validate_file_upload(valid_text)[0] is True
    assert validate_file_upload(invalid_image)[0] is False


def test_admin_write_rejects_cross_origin_request():
    import asyncio
    from starlette.requests import Request
    from starlette.responses import Response
    from core.middleware import error_handling_middleware

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/admin/events/delete/1",
        "headers": [(b"origin", b"https://attacker.example")],
        "query_string": b"",
        "scheme": "https",
        "server": ("shrikrishnaudhavmemorialtrust.org", 443),
        "client": ("127.0.0.1", 12345),
    }
    request = Request(scope)

    async def next_handler(_request):
        return Response("ok")

    response = asyncio.run(error_handling_middleware(request, next_handler))
    assert response.status_code == 403


def test_receipt_qr_flowable_renders_without_image_dependencies():
    from io import BytesIO
    from reportlab.pdfgen import canvas
    from services.receipt_service import QRCodeFlowable

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    flowable = QRCodeFlowable("Trust receipt test", size=100)
    width, height = flowable.wrap(100, 100)
    assert width == 100 and height == 100
    flowable.drawOn(pdf, 0, 0)
    pdf.save()
    assert buffer.getvalue().startswith(b"%PDF")


def test_live_asgi_routes_render_and_enforce_admin_origin():
    import asyncio
    import httpx
    import main

    async def exercise():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="https://shrikrishnaudhavmemorialtrust.org",
        ) as client:
            about = await client.get("/about")
            assert about.status_code == 200
            assert "About" in about.text
            assert about.headers["x-content-type-options"] == "nosniff"
            assert about.headers["x-frame-options"] == "DENY"
            assert about.headers["referrer-policy"] == "strict-origin-when-cross-origin"

            login_page = await client.get("/admin/login")
            assert login_page.status_code == 200

            dashboard = await client.get("/admin/dashboard")
            assert dashboard.status_code == 401
            assert dashboard.headers["cache-control"] == "no-store"

            cross_origin = await client.post(
                "/admin/events/delete/999",
                headers={"Origin": "https://attacker.example"},
            )
            assert cross_origin.status_code == 403

            cross_origin_event_api = await client.post(
                "/api/events/",
                json={},
                headers={"Origin": "https://attacker.example"},
            )
            assert cross_origin_event_api.status_code == 403

            same_origin_unauthenticated = await client.post(
                "/admin/events/delete/999",
                headers={"Origin": "https://shrikrishnaudhavmemorialtrust.org"},
            )
            assert same_origin_unauthenticated.status_code == 401

            health = await client.get("/api/health")
            assert health.status_code == 200

            missing_receipt = await client.get("/receipts/not-a-valid-token")
            assert missing_receipt.status_code == 404

            bad_host = await client.get("/about", headers={"Host": "attacker.example"})
            assert bad_host.status_code == 400

    asyncio.run(exercise())


def test_receipt_token_migration_is_additive_and_idempotent(monkeypatch):
    from sqlalchemy import create_engine, text, inspect
    import database

    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE donations (id INTEGER PRIMARY KEY)"))
        monkeypatch.setattr(database, "engine", engine)
        database.migrate_db()
        database.migrate_db()
        columns = {column["name"] for column in inspect(engine).get_columns("donations")}
        indexes = {index["name"] for index in inspect(engine).get_indexes("donations")}
        assert "receipt_token" in columns
        assert "ix_donations_receipt_token" in indexes
    finally:
        engine.dispose()


def test_render_environment_defaults_to_production_and_requires_secret():
    import os
    import subprocess
    import sys
    from pathlib import Path

    backend_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.pop("ENVIRONMENT", None)
    env.pop("SESSION_SECRET_KEY", None)
    env["RENDER"] = "true"
    missing_secret = subprocess.run(
        [sys.executable, "-c", "import core.config"],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert missing_secret.returncode != 0
    assert "SESSION_SECRET_KEY must be set in production" in missing_secret.stderr

    env["SESSION_SECRET_KEY"] = "S" * 40
    valid_secret = subprocess.run(
        [sys.executable, "-c", "import core.config; assert core.config.ENVIRONMENT == 'production'"],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert valid_secret.returncode == 0, valid_secret.stderr
