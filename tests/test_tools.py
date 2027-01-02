"""Tests for the 4 bug classes in CLAUDE.md. Every shipment is built in the test."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, mock_open, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Importing tools.py loads data/shipments.json and rag (Groq + ChromaDB).
# Stub both so these tests need no data files, API key, or network.
# Stub dotenv too, so the tests never read the real .env.
dotenv = MagicMock()
with patch.dict(sys.modules, {"rag": SimpleNamespace(retrieve=None), "dotenv": dotenv}), \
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
        "destination_type": "domestic",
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

def test_tools_loads_env_file_itself(monkeypatch):
    import importlib
    import sys
    from unittest.mock import MagicMock

    fake_dotenv = MagicMock()
    monkeypatch.setitem(sys.modules, "dotenv", fake_dotenv)   # put a fake dotenv in place
    importlib.reload(tools)                                    # re-run tools.py's top-level code
    fake_dotenv.load_dotenv.assert_called_once_with()

def test_today_uses_the_system_date_without_an_override(monkeypatch):
    class FakeDate(date):
        @classmethod
        def today(cls):
            return cls(2030, 1, 2)

    monkeypatch.setattr(tools, "date", FakeDate)
    monkeypatch.setenv("CLAIMBACK_TODAY", "")       # empty means no override

    assert tools.today() == date(2030, 1, 2)


def test_date_is_read_at_each_check(monkeypatch):
    add_shipments(make_shipment("AGING", days_ago=60))
    assert tools.check_eligibility("AGING", SELLER)["verdict"] == "FILE"

    monkeypatch.setenv("CLAIMBACK_TODAY", (TODAY + timedelta(days=1)).isoformat())

    assert tools.check_eligibility("AGING", SELLER)["verdict"] == "REFUSE"


@pytest.mark.parametrize("bad_date", ["12/25/2026", "2026-02-30", "tomorrow"])
def test_invalid_date_override_gives_a_clear_error(monkeypatch, bad_date):
    monkeypatch.setenv("CLAIMBACK_TODAY", bad_date)

    with pytest.raises(ValueError) as error:
        tools.today()

    assert str(error.value) == f"CLAIMBACK_TODAY must be YYYY-MM-DD, got '{bad_date}'."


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
                                destination_type="military", surface_only=surface_only))

    result = tools.check_eligibility("MIL", SELLER)

    assert result["verdict"] == verdict


@pytest.mark.parametrize("status", ["damaged", "missing_contents"])
def test_military_damage_keeps_the_60_day_limit(status):
    # rule 1.4a sets 60 days for damage; the military chart is only for lost articles
    add_shipments(make_shipment("DAY-60", days_ago=60, status=status, destination_type="military"),
                  make_shipment("DAY-61", days_ago=61, status=status, destination_type="military"))

    assert tools.check_eligibility("DAY-60", SELLER)["verdict"] == "FILE"
    assert tools.check_eligibility("DAY-61", SELLER)["verdict"] == "REFUSE"


def test_lost_domestic_at_day_61_is_refused():
    add_shipments(make_shipment("DOMESTIC", days_ago=61, status="lost", destination_type="domestic"))

    assert tools.check_eligibility("DOMESTIC", SELLER)["verdict"] == "REFUSE"


def test_lost_military_at_day_61_is_within_its_window():
    add_shipments(make_shipment("MILITARY", days_ago=61, status="lost", destination_type="military"))

    result = tools.check_eligibility("MILITARY", SELLER)

    assert result["verdict"] == "FILE"
    assert result["days_left_to_file"] == 365 - 61


def test_missing_destination_type_is_treated_as_domestic():
    shipment = make_shipment("IMPORTED", days_ago=61, status="lost")
    del shipment["destination_type"]
    add_shipments(shipment)

    assert tools.check_eligibility("IMPORTED", SELLER)["verdict"] == "REFUSE"


# Approval rechecks eligibility
def test_eligible_draft_can_be_approved():
    add_shipments(make_shipment("TEST-1"))
    tools.draft_claim("TEST-1", SELLER)

    assert tools.approve_claim("TEST-1", SELLER)["approved"] is True
    assert tools._load_claims()["TEST-1"]["status"] == "approved"


def test_draft_cannot_be_approved_after_the_deadline(monkeypatch):
    add_shipments(make_shipment("TEST-1", days_ago=60))
    tools.draft_claim("TEST-1", SELLER)
    monkeypatch.setenv("CLAIMBACK_TODAY", (TODAY + timedelta(days=1)).isoformat())

    result = tools.approve_claim("TEST-1", SELLER)

    assert result["approved"] is False
    assert "60-day" in result["message"]
    assert tools._load_claims()["TEST-1"]["status"] == "pending_approval"


@pytest.mark.parametrize("change, reason", [
    ({"existing_claim": True}, "already exists"),
    ({"mailing_date": None}, "mailing_date"),
    ({"documents": {"mailing_receipt": True, "proof_of_value": False, "packaging_kept": True}}, "proof of value"),
])
def test_draft_cannot_be_approved_if_the_shipment_changed(change, reason):
    add_shipments(make_shipment("TEST-1"))
    tools.draft_claim("TEST-1", SELLER)
    tools.SHIPMENTS["TEST-1"].update(change)

    result = tools.approve_claim("TEST-1", SELLER)

    assert result["approved"] is False
    assert reason in result["message"]
    assert tools._load_claims()["TEST-1"]["status"] == "pending_approval"


# Drafting everything that can be filed
def test_draft_all_fileable_drafts_only_file_shipments_for_this_seller(monkeypatch):
    needs_documents = make_shipment("SHP-2")
    needs_documents["documents"]["proof_of_value"] = False
    shipments = [make_shipment("SHP-1"), needs_documents, make_shipment("SHP-3", insured=False),
                 make_shipment("SHP-4", status="lost", days_ago=5), make_shipment("SHP-5", mailing_date=None),
                 make_shipment("SHP-6", seller_id="someone_else"), make_shipment("SHP-7")]
    monkeypatch.setattr(tools, "SHIPMENTS", {s["shipment_id"]: s for s in shipments})

    result = tools.draft_all_fileable(SELLER)

    saved = tools._load_claims()
    assert set(saved) == {"SHP-1", "SHP-7"} == {c["shipment_id"] for c in result["drafted"]}
    assert all(c["status"] == "pending_approval" for c in saved.values())


def test_draft_all_fileable_never_drafts_twice(monkeypatch):
    monkeypatch.setattr(tools, "SHIPMENTS", {i: make_shipment(i) for i in ("SHP-1", "SHP-2")})
    tools.draft_claim("SHP-1", SELLER)

    first, second = tools.draft_all_fileable(SELLER), tools.draft_all_fileable(SELLER)

    assert [c["shipment_id"] for c in first["drafted"]] == ["SHP-2"]
    assert [c["shipment_id"] for c in first["already_drafted"]] == ["SHP-1"]
    assert second["drafted"] == [] and len(second["already_drafted"]) == 2
    assert len(tools._load_claims()) == 2

@pytest.mark.parametrize("decide", [tools.approve_claim, tools.reject_claim])
def test_decided_claim_blocks_a_new_draft(monkeypatch, decide):
    monkeypatch.setattr(tools, "SHIPMENTS", {i: make_shipment(i) for i in ("SHP-1", "SHP-2")})
    tools.draft_claim("SHP-1", SELLER)
    decide("SHP-1", SELLER)

    check = tools.check_eligibility("SHP-1", SELLER)
    result = tools.draft_all_fileable(SELLER)

    assert check["verdict"] == "REFUSE"
    assert "already" in check["blocking_reasons"][0]["reason"]
    assert [c["shipment_id"] for c in result["drafted"]] == ["SHP-2"]
    assert result["already_drafted"] == []


def test_drafts_come_with_the_real_days_left(monkeypatch):
    monkeypatch.setattr(tools, "SHIPMENTS", {"SHP-1": make_shipment("SHP-1", days_ago=30)})

    result = tools.draft_all_fileable(SELLER)

    assert result["drafted"][0]["days_left_to_file"] == 30
    assert "days_left_to_file" not in tools._load_claims()["SHP-1"]   # never saved: it goes stale


def test_lookup_includes_the_real_verdict():
    add_shipments(make_shipment("TEST-1", insured=False))

    result = tools.lookup_shipment("TEST-1", SELLER)

    assert result["shipment"]["shipment_id"] == "TEST-1"
    assert result["eligibility"]["verdict"] == "REFUSE"


def fake_classifier(label, conf=0.99):
    return lambda text, use_llm=True: {"label": label, "confidence": conf, "source": "distilbert"}


def note_ship(**kw):
    s = {"shipment_id": "SHP-T1", "seller_id": "seller_b", "status": "damaged",
         "category": "general", "seller_note": "some note"}
    s.update(kw)
    return s


def test_note_that_matches_status_gives_no_warning(monkeypatch):
    monkeypatch.setattr(tools, "classify_note", fake_classifier("damaged"))
    assert tools._note_check(note_ship())["warning"] is None


def test_note_saying_item_was_fine_warns(monkeypatch):
    monkeypatch.setattr(tools, "classify_note", fake_classifier("not_a_claim"))
    assert "confirm before filing" in tools._note_check(note_ship())["warning"]


def test_spoiled_note_on_non_perishable_warns(monkeypatch):
    monkeypatch.setattr(tools, "classify_note", fake_classifier("perishable_spoiled"))
    assert "[4.3]" in tools._note_check(note_ship(category="general"))["warning"]


def test_empty_note_is_skipped(monkeypatch):
    monkeypatch.setattr(tools, "classify_note", fake_classifier("damaged"))
    assert tools._note_check(note_ship(seller_note="   ")) is None


def test_note_never_changes_the_verdict(monkeypatch):
    monkeypatch.setenv("CLAIMBACK_TODAY", "2026-12-25")
    eligible = note_ship(
        shipment_id="SHP-T2", status="damaged", mailing_date="2026-12-01",
        service="Priority Mail", insured=True, insurance_amount=100.0, declared_value=80.0,
        existing_claim=False, destination_type="domestic",
        documents={"proof_of_value": True, "mailing_receipt": True,
                   "packaging_kept": True, "photos": True})
    monkeypatch.setattr(tools, "SHIPMENTS", {"SHP-T2": eligible})
    monkeypatch.setattr(tools, "classify_note", fake_classifier("not_a_claim"))

    r = tools.check_eligibility("SHP-T2", "seller_b")
    assert r["verdict"] == "FILE"                       # the note didn't change it
    assert "confirm before filing" in r["next_step"]    # but the seller gets warned

def test_missed_claims_only_when_confident_and_own_seller(monkeypatch):
    monkeypatch.setattr(tools, "SHIPMENTS", {
        "A": note_ship(shipment_id="A", status="delivered"),
        "B": note_ship(shipment_id="B", status="delivered", seller_id="seller_a")})
    monkeypatch.setattr(tools, "classify_note", fake_classifier("lost", 0.99))
    assert [s["shipment_id"] for s in tools.find_missed_claims("seller_b")["shipments"]] == ["A"]
    monkeypatch.setattr(tools, "classify_note", fake_classifier("lost", 0.80))
    assert tools.find_missed_claims("seller_b")["count"] == 0


def sample(monkeypatch):
    rows = [make_shipment("SHP-1", days_ago=10, seller_id="seller_b"),
            make_shipment("SHP-2", days_ago=50, seller_id="seller_b")]
    monkeypatch.setattr(tools, "_sample_rows", lambda: rows)


def test_sample_data_copies_with_tagged_ids_and_fresh_dates(monkeypatch):
    sample(monkeypatch)
    monkeypatch.setenv("CLAIMBACK_TODAY", "2027-01-04")          # 10 days after the demo was made

    result = tools.add_sample_data("seller_9f3a2b7c")

    assert result["added"] == 2
    copy = tools.SHIPMENTS["SHP-1-9f3a2b"]
    assert copy["seller_id"] == "seller_9f3a2b7c"
    assert copy["mailing_date"] == "2026-12-25"                  # still 10 days before "today"
    assert tools.check_eligibility("SHP-1-9f3a2b", "seller_9f3a2b7c")["days_left_to_file"] == 50


def test_sample_data_only_fills_an_empty_account(monkeypatch):
    sample(monkeypatch)
    tools.add_sample_data("seller_9f3a2b7c")

    assert tools.add_sample_data("seller_9f3a2b7c")["added"] == 0
    assert tools.shipment_count("seller_9f3a2b7c") == 2


def test_two_sellers_get_separate_copies(monkeypatch):
    sample(monkeypatch)
    tools.add_sample_data("seller_aaaaaa11")
    tools.add_sample_data("seller_bbbbbb22")

    assert tools.shipment_count("seller_aaaaaa11") == 2 and tools.shipment_count("seller_bbbbbb22") == 2


def test_sample_data_comes_with_one_draft_and_leaves_the_rest(monkeypatch):
    sample(monkeypatch)                                          # both sample shipments can be filed

    result = tools.add_sample_data("seller_9f3a2b7c")
    claims = tools._load_claims()

    assert result["drafted"] in claims and len(claims) == 1
    assert claims[result["drafted"]]["status"] == "pending_approval"
    assert len(tools.draft_all_fileable("seller_9f3a2b7c")["drafted"]) == 1   # one left for the agent


HEADER = ("shipment_id,service,mailing_date,status,declared_value,insured,insurance_amount,"
          "mailing_receipt,proof_of_value,packaging_kept,photos,seller_note\n")
GOOD = "A-1,Priority Mail,2026-12-01,damaged,40,yes,40,yes,yes,yes,yes,box arrived crushed\n"


def test_good_csv_is_saved_with_tagged_ids_and_can_be_checked():
    result = tools.import_shipments_csv(HEADER + GOOD, "seller_9f3a2b7c")

    assert result == {"ok": True, "added": 1, "updated": 0}
    assert tools.check_eligibility("A-1-9f3a2b", "seller_9f3a2b7c")["verdict"] == "FILE"


def test_any_bad_row_saves_nothing_and_lists_every_error():
    bad = ("A-2,Priority Mail,Dec 3,damaged,forty,yes,40,yes,yes,yes,yes,\n"
           "A-3,Carrier Pigeon,2026-12-01,,40,maybe,40,yes,yes,yes,yes,\n")

    result = tools.import_shipments_csv(HEADER + GOOD + bad, "seller_9f3a2b7c")

    assert result["ok"] is False and tools.shipment_count("seller_9f3a2b7c") == 0
    text = " ".join(result["errors"])
    for expected in ["Row 3: mailing_date 'Dec 3'", "Row 3: declared_value 'forty'",
                     "Row 4: service 'Carrier Pigeon'", "Row 4: status is empty", "Row 4: insured 'maybe'"]:
        assert expected in text


def test_reuploading_an_id_updates_it():
    tools.import_shipments_csv(HEADER + GOOD, "seller_9f3a2b7c")
    result = tools.import_shipments_csv(HEADER + GOOD.replace("damaged", "lost"), "seller_9f3a2b7c")

    assert result == {"ok": True, "added": 0, "updated": 1}
    assert tools.SHIPMENTS["A-1-9f3a2b"]["status"] == "lost"


def test_two_sellers_can_use_the_same_ids():
    tools.import_shipments_csv(HEADER + GOOD, "seller_aaaaaa11")
    tools.import_shipments_csv(HEADER + GOOD, "seller_bbbbbb22")

    assert tools.shipment_count("seller_aaaaaa11") == 1 and tools.shipment_count("seller_bbbbbb22") == 1


@pytest.mark.parametrize("text, message", [
    ("shipment_id,status\nA-1,lost\n", "missing these columns"),
    (HEADER, "no shipments"),
    (HEADER + GOOD + GOOD, "appears more than once"),
    (HEADER + GOOD * 201, "at most 200"),
])
def test_files_that_cant_be_imported(text, message):
    result = tools.import_shipments_csv(text, "seller_9f3a2b7c")
    assert result["ok"] is False and message in " ".join(result["errors"])


def test_each_note_is_labeled_once_at_upload_and_kept(monkeypatch):
    calls = []
    monkeypatch.setattr(tools, "classify_note", lambda text, use_llm=True:
                        calls.append(text) or {"label": "damaged", "confidence": 0.99, "source": "distilbert"})
    tools.import_shipments_csv(HEADER + GOOD, "seller_9f3a2b7c")
    tools.check_eligibility("A-1-9f3a2b", "seller_9f3a2b7c")           # reads the saved label

    assert calls == ["box arrived crushed"]
    assert tools.SHIPMENTS["A-1-9f3a2b"]["note_label"] == "damaged"


def approved_claim(status="damaged"):
    add_shipments(make_shipment("TEST-1", days_ago=20, status=status))
    tools.draft_claim("TEST-1", SELLER)
    tools.approve_claim("TEST-1", SELLER)


def test_packet_has_the_form_fields_the_files_and_the_deadline():
    approved_claim()

    p = tools.claim_packet("TEST-1", SELLER)

    fields = {f["label"]: f["value"] for f in p["fields"]}
    assert fields["Shipping date"] == "2026-12-05" and fields["Amount to claim"] == "40.00"
    assert p["deadline"] == "2027-02-03" and p["days_left"] == 40          # damaged: 60 days from mailing
    assert any("Photos" in d["document"] for d in p["documents"])
    assert p["file_url"].startswith("https://www.usps.com/")


def test_lost_packages_need_no_photos():
    approved_claim(status="lost")
    assert not any("Photos" in d["document"] for d in tools.claim_packet("TEST-1", SELLER)["documents"])


def test_another_seller_cant_see_the_packet():
    approved_claim()
    assert tools.claim_packet("TEST-1", "seller_someone_else")["found"] is False
