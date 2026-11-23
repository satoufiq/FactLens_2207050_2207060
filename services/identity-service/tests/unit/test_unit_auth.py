"""Unit tests, component: authentication (10)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from factlens_common.schema import Base, User

from src.core.jwt import create_access_token, create_refresh_token, decode_token
from src.schemas.auth import UserLoginRequest, UserRegisterRequest
from src.services.auth_service import AuthService


@pytest.fixture()
def auth():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield AuthService(session)
    session.close()


def account(**kw):
    return UserRegisterRequest(**{"email": "Rahim@Example.com", "password": "secret-123", "full_name": "Rahim Uddin", **kw})


def login(email="rahim@example.com", password="secret-123"):
    return UserLoginRequest(email=email, password=password)


def test_register_returns_both_tokens_and_the_user(auth):
    r = auth.register(account())
    assert r.access_token and r.refresh_token and r.user.full_name == "Rahim Uddin"


def test_email_is_stored_lower_case(auth):
    assert auth.register(account()).user.email == "rahim@example.com"


def test_password_is_stored_as_bcrypt_never_in_plain_text(auth):
    auth.register(account())
    stored = auth.db.query(User).one().password_hash
    assert stored.startswith("$2") and "secret-123" not in stored


def test_duplicate_email_is_a_conflict(auth):
    auth.register(account())
    with pytest.raises(HTTPException) as e:
        auth.register(account(email="RAHIM@example.com"))
    assert e.value.status_code == 409


def test_nobody_can_register_as_admin(auth):
    assert auth.register(account(role="ROLE_ADMIN")).user.role == "ROLE_ANALYST"


def test_login_with_the_right_password(auth):
    auth.register(account())
    assert auth.login(login()).user.email == "rahim@example.com"


def test_wrong_password_and_unknown_email_give_the_same_answer(auth):
    auth.register(account())
    answers = []
    for attempt in (login(password="wrong"), login(email="nobody@example.com")):
        with pytest.raises(HTTPException) as e:
            auth.login(attempt)
        answers.append((e.value.status_code, e.value.detail))
    assert answers[0] == answers[1] and answers[0][0] == 401


def test_deactivated_account_cannot_log_in(auth):
    auth.register(account())
    auth.db.query(User).one().is_active = False
    auth.db.commit()
    with pytest.raises(HTTPException) as e:
        auth.login(login())
    assert e.value.status_code == 401


def test_tokens_carry_their_type_and_expire():
    access = decode_token(create_access_token({"sub": "1"}))
    refresh = decode_token(create_refresh_token({"sub": "1"}))
    assert access["type"] == "access" and refresh["type"] == "refresh"
    assert decode_token(create_access_token({"sub": "1"}, timedelta(seconds=-5))) is None
    assert decode_token("not.a.token") is None
    assert create_refresh_token({"sub": "1"}) != create_refresh_token({"sub": "1"}), "two sessions must not share a token"


def test_registration_input_is_validated():
    for bad in ({"email": "not-an-email"}, {"password": "123"}, {"full_name": "x"}):
        with pytest.raises(ValidationError):
            account(**bad)
