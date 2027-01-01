"""Clerk login checks. We make our own key pair and sign fake Clerk tokens with it,
so these tests never call Clerk or touch the database."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

import api
import tools

ISSUER = "https://test-clerk.example"
ORIGIN = "http://localhost:5173"
CLERK_USER = "user_test_123"

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)          # stands in for Clerk's key
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)    # an attacker's key


class FakeJWKS:
    """Stands in for PyJWKClient: always hands back the public half of KEY."""
    def get_signing_key_from_jwt(self, token):
        return type("SigningKey", (), {"key": KEY.public_key()})()


@pytest.fixture(autouse=True)
def clerk_mode(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "AUTH_MODE", "clerk")
    monkeypatch.setattr(api, "CLERK_ISSUER", ISSUER)
    monkeypatch.setattr(api, "_jwks", FakeJWKS())
    # pretend the database links CLERK_USER to seller_b, and nobody else
    monkeypatch.setattr(api, "seller_for_clerk_user", lambda uid: "seller_b" if uid == CLERK_USER else None)
    monkeypatch.setattr(tools, "CLAIMS_FILE", str(tmp_path / "claims.json"))
    api.limiter.reset()


def make_token(key=KEY, **overrides):
    """A token like Clerk's. Pass overrides to break one thing at a time."""
    now = int(time.time())
    claims = {"sub": CLERK_USER, "iss": ISSUER, "azp": ORIGIN, "iat": now, "exp": now + 60}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}   # exp=None means "leave exp out"
    return jwt.encode(claims, key, algorithm="RS256")


def login(token):
    """Runs the same check every endpoint runs, and returns the seller or the HTTP error."""
    try:
        return api.current_seller(authorization=f"Bearer {token}", x_seller_id=None)
    except HTTPException as e:
        return e


def test_valid_token_maps_to_the_linked_seller():
    assert login(make_token()) == "seller_b"


def test_no_token_is_refused():
    with pytest.raises(HTTPException) as e:
        api.current_seller(authorization=None, x_seller_id=None)
    assert e.value.status_code == 401


@pytest.mark.parametrize("bad_token", [
    pytest.param(lambda: make_token(exp=int(time.time()) - 60), id="expired"),
    pytest.param(lambda: make_token(iss="https://someone-else.example"), id="wrong issuer"),
    pytest.param(lambda: make_token(key=OTHER_KEY), id="signed by another key"),
    pytest.param(lambda: make_token(exp=None), id="no expiry"),
    pytest.param(lambda: "not-a-token", id="garbage"),
])
def test_bad_tokens_are_refused(bad_token):
    err = login(bad_token())
    assert isinstance(err, HTTPException) and err.status_code == 401


def test_token_for_another_site_is_refused():
    err = login(make_token(azp="https://evil.example"))
    assert err.status_code == 401 and "unknown site" in err.detail


def test_old_seller_header_is_ignored_in_clerk_mode():
    with pytest.raises(HTTPException) as e:
        api.current_seller(authorization=None, x_seller_id="seller_b")
    assert e.value.status_code == 401


def test_first_sign_in_creates_a_seller(monkeypatch):
    created = []
    monkeypatch.setattr(api, "create_seller_for_clerk_user", lambda uid: created.append(uid) or "seller_new")
    assert login(make_token(sub="user_brand_new")) == "seller_new"
    assert created == ["user_brand_new"]


def test_returning_user_gets_their_existing_seller(monkeypatch):
    monkeypatch.setattr(api, "create_seller_for_clerk_user", lambda uid: pytest.fail("made a second account"))
    assert login(make_token()) == "seller_b"


def test_real_endpoint_accepts_a_valid_token():
    client = TestClient(api.app)
    ok = client.get("/claims", headers={"Authorization": f"Bearer {make_token()}"})
    expired = client.get("/claims", headers={"Authorization": f"Bearer {make_token(exp=int(time.time()) - 60)}"})
    assert ok.status_code == 200
    assert expired.status_code == 401
