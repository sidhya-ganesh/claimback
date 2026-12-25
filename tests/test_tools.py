"""Tests for the 4 bug classes in CLAUDE.md. Every shipment is built in the test."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import mock_open, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Importing tools.py loads data/shipments.json and rag (Groq + ChromaDB).
# Stub both so these tests need no data files, API key, or network.
with patch.dict(sys.modules, {"rag": SimpleNamespace(retrieve=None)}), \
        patch("builtins.open", mock_open(read_data="[]")):
    import tools

TODAY = date(2026, 12, 25)
SELLER = "seller_test"


@pytest.fixture(autouse=True)
def isolated_tools(monkeypatch, tmp_path):
    """Fixed date, no shipments, and a temporary claims file for each test."""
    monkeypatch.setattr(tools, "TODAY", TODAY)
    monkeypatch.setattr(tools, "SHIPMENTS", {})
    monkeypatch.setattr(tools, "CLAIMS_FILE", str(tmp_path / "claims.json"))


def make_shipment(shipment_id, days_ago=30, **overrides):
    """A shipment that is eligible to file unless overrides say otherwise."""
    shipment = {
        "shipment_id": shipment_id,
        "tracking_number": "9400000000000000000000",
        "seller_id": SELLER,
        "carrier": "USPS",
        "service": "Priority Mail",
        "mailing_date": (TODAY - timedelta(days=days_ago)).isoformat(),
        "status": "damaged",
        "last_scan_date": TODAY.isoformat(),
        "contents": "Ceramic mug",
        "category": "fragile",
        "declared_value": 40.0,
        "insured": True,
        "insurance_amount": 40.0,
        "documents": {
            "mailing_receipt": True,
            "proof_of_value": True,
            "packaging_kept": True,
            "photos": True,
        },
        "seller_note": "",
        "existing_claim": False,
    }
    shipment.update(overrides)
    return shipment


def add_shipments(*shipments):
    for s in shipments:
        tools.SHIPMENTS[s["shipment_id"]] = s


# Test 1: no duplicates
def test_drafting_twice_creates_only_one_draft():
    add_shipments(make_shipment("TEST-1"))

    first = tools.draft_claim("TEST-1", SELLER)
    second = tools.draft_claim("TEST-1", SELLER)

    assert first["drafted"] is True
    assert first["claim"]["status"] == "pending_approval"
    assert second["drafted"] is False
    assert "already exists" in second["message"]
    with open(tools.CLAIMS_FILE) as f:
        assert json.load(f) == {"TEST-1": first["claim"]}


# Test 2: counts what changed
def test_count_includes_only_problem_shipments():
    add_shipments(
        make_shipment("LOST", status="lost"),
        make_shipment("DAMAGED", status="damaged"),
        make_shipment("MISSING", status="missing_contents"),
        make_shipment("DELIVERED", status="delivered"),
        make_shipment("IN-TRANSIT", status="in_transit"),
        make_shipment("OTHER-SELLER", seller_id="someone_else"),
    )

    result = tools.check_all_problem_shipments(SELLER)

    assert result["count"] == 3
    assert {r["shipment_id"] for r in result["results"]} == {"LOST", "DAMAGED", "MISSING"}


# Test 3: missing input
@pytest.mark.parametrize("missing_as", ["absent", None, "", "12/01/2026"])
def test_missing_mailing_date_returns_clear_error(missing_as):
    shipment = make_shipment("NO-DATE")
    if missing_as == "absent":
        del shipment["mailing_date"]
    else:
        shipment["mailing_date"] = missing_as
    add_shipments(shipment)

    result = tools.check_eligibility("NO-DATE", SELLER)

    assert "mailing_date" in result["error"]
    assert "verdict" not in result
    assert "days_left_to_file" not in result    # no guessed deadline


def test_missing_mailing_date_is_not_drafted():
    add_shipments(make_shipment("NO-DATE", mailing_date=None))

    result = tools.draft_claim("NO-DATE", SELLER)

    assert result["drafted"] is False
    assert "mailing_date" in result["message"]
    assert tools._load_claims() == {}


def test_missing_mailing_date_does_not_break_batch_check():
    add_shipments(make_shipment("OK"), make_shipment("NO-DATE", mailing_date=None))

    result = tools.check_all_problem_shipments(SELLER)

    assert result["count"] == 2
    assert [r["shipment_id"] for r in result["results"]] == ["NO-DATE", "OK"]
    assert "mailing_date" in result["results"][0]["error"]
    assert result["results"][1]["verdict"] == "FILE"


# Test 4: right date
def test_damaged_mailed_61_days_ago_is_refused():
    add_shipments(make_shipment("LATE", days_ago=61, status="damaged"))

    result = tools.check_eligibility("LATE", SELLER)

    assert result["verdict"] == "REFUSE"
    # the deadline is the only reason, so nothing else can cause the refusal
    assert len(result["blocking_reasons"]) == 1
    assert "60-day" in result["blocking_reasons"][0]["reason"]


def test_lost_mailed_10_days_ago_must_wait():
    add_shipments(make_shipment("EARLY", days_ago=10, status="lost"))

    result = tools.check_eligibility("EARLY", SELLER)

    assert result["verdict"] == "WAIT"
    assert result["wait_days"] == 5             # 15-day minimum
