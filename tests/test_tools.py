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
    monkeypatch.setenv("CLAIMBACK_TODAY", TODAY.isoformat())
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
        "destination": "domestic",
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


# Exact cutoffs from rule 1.4
@pytest.mark.parametrize("status, service, days_ago, verdict", [
    ("damaged", "Priority Mail", 60, "FILE"),           # last day to file
    ("lost", "Priority Mail", 60, "FILE"),
    ("lost", "Priority Mail", 61, "REFUSE"),
    ("lost", "Priority Mail", 14, "WAIT"),
    ("lost", "Priority Mail", 15, "FILE"),              # first day to file
    ("lost", "Priority Mail Express", 6, "WAIT"),
    ("lost", "Priority Mail Express", 7, "FILE"),       # Express has a 7-day minimum
    ("damaged", "Priority Mail", 0, "FILE"),            # damage has no minimum
])
def test_filing_window_cutoffs(status, service, days_ago, verdict):
    add_shipments(make_shipment("EDGE", days_ago=days_ago, status=status, service=service))

    result = tools.check_eligibility("EDGE", SELLER)

    assert result["verdict"] == verdict
    assert result["days_left_to_file"] == max(60 - days_ago, 0)


def test_future_mailing_date_returns_clear_error():
    add_shipments(make_shipment("FUTURE", days_ago=-1))

    result = tools.check_eligibility("FUTURE", SELLER)

    assert "mailing_date" in result["error"]
    assert "future" in result["error"]
    assert "verdict" not in result


# The current date
def test_today_is_the_real_date_without_an_override(monkeypatch):
    monkeypatch.delenv("CLAIMBACK_TODAY")
    before = date.today()

    result = tools.today()

    assert before <= result <= date.today()


def test_date_is_read_at_each_check(monkeypatch):
    add_shipments(make_shipment("AGING", days_ago=60))
    assert tools.check_eligibility("AGING", SELLER)["verdict"] == "FILE"

    monkeypatch.setenv("CLAIMBACK_TODAY", (TODAY + timedelta(days=1)).isoformat())

    assert tools.check_eligibility("AGING", SELLER)["verdict"] == "REFUSE"


def test_invalid_date_override_is_an_error(monkeypatch):
    monkeypatch.setenv("CLAIMBACK_TODAY", "12/25/2026")

    with pytest.raises(ValueError, match="CLAIMBACK_TODAY"):
        tools.today()


# Extra spaces around an ID must not crash drafting or create a second draft
def test_spaces_around_id_do_not_crash_or_duplicate_a_draft():
    add_shipments(make_shipment("TEST-1"))

    first = tools.draft_claim(" TEST-1 ", SELLER)
    second = tools.draft_claim("TEST-1", SELLER)

    assert first["drafted"] is True
    assert second["drafted"] is False
    assert list(tools._load_claims()) == ["TEST-1"]


# Military mail (APO/FPO/DPO): lost packages have their own windows in rule 1.4
@pytest.mark.parametrize("service, surface_only, days_ago, verdict", [
    ("Priority Mail Express", False, 20, "WAIT"),
    ("Priority Mail Express", False, 21, "FILE"),
    ("Priority Mail Express", False, 180, "FILE"),
    ("Priority Mail Express", False, 181, "REFUSE"),
    ("Priority Mail", False, 44, "WAIT"),
    ("Priority Mail", False, 45, "FILE"),
    ("Registered Mail", False, 365, "FILE"),
    ("Registered Mail", False, 366, "REFUSE"),
    ("Priority Mail", True, 74, "WAIT"),
    ("Priority Mail", True, 75, "FILE"),
    ("Priority Mail", True, 366, "REFUSE"),
])
def test_lost_military_mail_cutoffs(service, surface_only, days_ago, verdict):
    add_shipments(make_shipment("MIL", days_ago=days_ago, status="lost", service=service,
                                destination="military", surface_only=surface_only))

    result = tools.check_eligibility("MIL", SELLER)

    assert result["verdict"] == verdict
    assert "note" not in result


@pytest.mark.parametrize("status", ["damaged", "missing_contents"])
def test_military_damage_keeps_the_60_day_limit(status):
    # rule 1.4a sets 60 days for damage; the military chart is only for lost articles
    add_shipments(make_shipment("DAY-60", days_ago=60, status=status, destination="military"),
                  make_shipment("DAY-61", days_ago=61, status=status, destination="military"))

    assert tools.check_eligibility("DAY-60", SELLER)["verdict"] == "FILE"
    assert tools.check_eligibility("DAY-61", SELLER)["verdict"] == "REFUSE"


@pytest.mark.parametrize("destination", [None, "", "APO"])
def test_lost_with_unknown_destination_is_flagged(destination):
    add_shipments(make_shipment("UNKNOWN", days_ago=61, status="lost", destination=destination))

    result = tools.check_eligibility("UNKNOWN", SELLER)

    assert result["verdict"] == "REFUSE"        # domestic limits are assumed
    assert "APO/FPO/DPO" in result["note"]


def test_unknown_destination_is_not_flagged_when_it_cannot_matter():
    damaged = make_shipment("DAMAGED")
    uninsured = make_shipment("UNINSURED", status="lost", insured=False)
    del damaged["destination"], uninsured["destination"]
    add_shipments(damaged, uninsured)

    assert "note" not in tools.check_eligibility("DAMAGED", SELLER)
    assert "note" not in tools.check_eligibility("UNINSURED", SELLER)


def test_draft_with_unknown_destination_saves_the_note():
    add_shipments(make_shipment("UNKNOWN", status="lost", destination=None),
                  make_shipment("DOMESTIC", status="lost"))

    result = tools.draft_claim("UNKNOWN", SELLER)
    tools.draft_claim("DOMESTIC", SELLER)

    assert result["drafted"] is True
    saved = tools._load_claims()
    assert "APO/FPO/DPO" in saved["UNKNOWN"]["note"]
    assert saved["UNKNOWN"]["status"] == "pending_approval"
    assert "note" not in saved["DOMESTIC"]


@pytest.mark.parametrize("days_ago", [5, 61])           # too early, too late
def test_undrafted_claim_with_unknown_destination_has_the_note(days_ago):
    add_shipments(make_shipment("UNKNOWN", days_ago=days_ago, status="lost", destination=None))

    result = tools.draft_claim("UNKNOWN", SELLER)

    assert result["drafted"] is False
    assert "APO/FPO/DPO" in result["note"]


def test_unknown_destination_past_domestic_deadline_is_not_called_final():
    add_shipments(make_shipment("UNKNOWN", days_ago=61, status="lost", destination=None),
                  make_shipment("DOMESTIC", days_ago=61, status="lost"))

    unknown = tools.check_eligibility("UNKNOWN", SELLER)
    domestic = tools.check_eligibility("DOMESTIC", SELLER)

    assert unknown["verdict"] == "REFUSE"       # still can't be drafted
    assert "military" in unknown["next_step"]
    assert "military" not in domestic["next_step"]


@pytest.mark.parametrize("service, last_day", [("Priority Mail", 365), ("Priority Mail Express", 180)])
def test_unknown_destination_is_final_after_the_military_deadline(service, last_day):
    add_shipments(
        make_shipment("OPEN", days_ago=last_day, status="lost", service=service, destination=None),
        make_shipment("CLOSED", days_ago=last_day + 1, status="lost", service=service, destination=None))

    assert "note" in tools.check_eligibility("OPEN", SELLER)
    closed = tools.check_eligibility("CLOSED", SELLER)
    assert closed["verdict"] == "REFUSE"
    assert "note" not in closed
    assert "military" not in closed["next_step"]
