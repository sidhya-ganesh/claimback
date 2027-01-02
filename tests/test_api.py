import pytest
from fastapi.testclient import TestClient

import api
import tools

client = TestClient(api.app)
B = {"x-seller-id": "seller_b"}
A = {"x-seller-id": "seller_a"}


@pytest.fixture(autouse=True)
def temp_claims(tmp_path, monkeypatch):
    """Every test gets its own empty claims file and a fixed date."""
    monkeypatch.setattr(tools, "CLAIMS_FILE", str(tmp_path / "claims.json"))
    monkeypatch.setenv("CLAIMBACK_TODAY", "2026-12-25")
    api.limiter.reset()                            # every test starts with a fresh limit

def test_health():
    assert client.get("/health").json() == {"ok": True}


def test_no_seller_is_rejected():
    assert client.get("/claims").status_code == 401
    assert client.get("/claims", headers={"x-seller-id": "nobody"}).status_code == 401


def test_sellers_only_see_their_own_claims():
    client.post("/claims/draft-all", headers=B)
    b_claims = client.get("/claims", headers=B).json()["claims"]
    assert b_claims and all(c["seller_id"] == "seller_b" for c in b_claims)
    a_ids = {c["shipment_id"] for c in client.get("/claims", headers=A).json()["claims"]}
    assert not a_ids & {c["shipment_id"] for c in b_claims}


def test_seller_cannot_approve_another_sellers_claim():
    client.post("/claims/draft-all", headers=B)
    sid = client.get("/claims", headers=B).json()["claims"][0]["shipment_id"]
    assert client.post(f"/claims/{sid}/approve", headers=A).status_code == 400
    assert tools._load_claims()[sid]["status"] == "pending_approval"


def test_approve_then_reject_is_refused():
    client.post("/claims/draft-all", headers=B)
    sid = client.get("/claims", headers=B).json()["claims"][0]["shipment_id"]
    assert client.post(f"/claims/{sid}/approve", headers=B).status_code == 200
    assert client.post(f"/claims/{sid}/reject", headers=B).status_code == 400


def test_reject_pending_draft():
    client.post("/claims/draft-all", headers=B)
    sid = client.get("/claims", headers=B).json()["claims"][0]["shipment_id"]
    r = client.post(f"/claims/{sid}/reject", headers=B)
    assert r.status_code == 200 and r.json()["claim"]["status"] == "rejected"


def test_unknown_shipment_is_404():
    assert client.get("/shipments/SHP-0000", headers=B).status_code == 404


def test_ask_uses_the_header_seller_not_the_body(monkeypatch):
    seen = {}
    monkeypatch.setattr(api, "run_agent", lambda q, s: seen.update(seller=s) or "ok")
    r = client.post("/ask", headers=B, json={"question": "hi", "seller_id": "seller_a"})
    assert r.json()["answer"] == "ok" and seen["seller"] == "seller_b"


def test_empty_question_is_rejected():
    assert client.post("/ask", headers=B, json={"question": ""}).status_code == 422

def test_ask_is_rate_limited(monkeypatch):
    monkeypatch.setattr(api, "run_agent", lambda q, s: "ok")
    codes = [client.post("/ask", headers=B, json={"question": "hi"}).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10
    assert codes[10] == 429                        # the 11th request in a minute is blocked


def test_upload_adds_shipments_for_the_signed_in_seller():
    csv = ("shipment_id,service,mailing_date,status,declared_value,insured,insurance_amount\n"
           "UP-1,Priority Mail,2026-12-01,lost,25,yes,25\n")
    r = client.post("/shipments/upload", headers=B, json={"csv": csv})
    assert r.json() == {"ok": True, "added": 1, "updated": 0}
    assert tools.SHIPMENTS.pop("UP-1-b")["seller_id"] == "seller_b"      # seller_b's tag is "b"
