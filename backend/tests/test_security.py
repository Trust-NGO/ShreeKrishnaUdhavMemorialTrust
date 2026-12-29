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
