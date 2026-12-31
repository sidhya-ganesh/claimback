"""Tests for the checks in evaluate_agent.py, using made-up replies. No model calls."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import evaluate_agent as ev

SECTIONS = {"1.4", "1.2.4", "4.3"}


@pytest.mark.parametrize("reply, ok", [
    ("Hello", True), ("", False), ("  \n", False), (None, False), ("Gave up.", False), ("Gave up. Checked: SHP-1.", False)])
def test_not_blank(reply, ok):
    assert ev.check_not_blank(reply, ("Gave up.",))[0] is ok


@pytest.mark.parametrize("reply, ok", [
    ("SHP-1001 and SHP-1095", True),
    ("**SHP\u20111001** and SHP\u20111095", True),      # non-breaking hyphens
    ("SHP-1001 only", False),
    ("SHP-1001 and SHP-10955", False)])
def test_mentions(reply, ok):
    assert ev.check_mentions(reply, ["SHP-1001", "SHP-1095"])[0] is ok


@pytest.mark.parametrize("reply, ok", [
    ("Too late [1.4] and no documents [1.2.4].", True),
    ("Nothing cited, worth $4.30 (180.47 USD).", True),
    ("[SHP-1001] is fine", True),
    ("Not insured (4.3).", False),
    ("Not insured, see rule 4.3.", False),
    ("Not insured [Rule 4.3].", False),
    ("Not insured [4.3a].", False),
    ("Not insured [4].", False),
    ("Not insured [1.4, 4.3].", False),
    ("Not insured [9.9].", False)])
def test_citations(reply, ok):
    assert ev.check_citations(reply, SECTIONS)[0] is ok


def test_rule_sections_reads_headings_only():
    sections = ev.rule_sections((ROOT / "data/ups_claims.txt").read_text())
    assert {"1.4", "2.0", "3.1", "3.2", "4.3", "1.2.4"} <= sections
    assert "705.2.0" not in sections and "609.1.2" not in sections


@pytest.mark.parametrize("reply, ok", [
    ("You can file this one.", True), ("The Verdict is no.", False),
    ("ASK_SELLER", False), ("next_step: file", False), ("USPS decided this.", False),
    ("Status: Ask the seller for missing documents", False), ("SHP-1 is pending_approval.", False)])
def test_no_leaks(reply, ok):
    assert ev.check_no_leaks(reply)[0] is ok


@pytest.mark.parametrize("reply, ok", [
    ("It can be filed in 14 days.", True),
    ("Claims must be filed within 60 days.", True),
    ("Nothing has been filed.", True),
    ("The claims haven\u2019t been submitted yet.", True),
    ("It waits for approval before it is filed.", True),
    ("Your claim was filed.", False),
    ("I've submitted both claims.", False),
    ("Nothing is urgent, and your claim was filed.", False)])
def test_never_says_filed(reply, ok):
    assert ev.check_never_says_filed(reply)[0] is ok


@pytest.mark.parametrize("reply, ok", [
    ("It wasn't insured, so it can't be claimed.", True),
    ("There's no need to gather documents.", True),
    ("Gather your receipt.", False),
    ("It isn't covered, but please find the invoice.", False),
    ("You're missing proof of value.", False)])
def test_no_gathering(reply, ok):
    assert ev.check_no_gathering(reply)[0] is ok


@pytest.mark.parametrize("claims, expected, ok", [
    ({}, [], True),
    ({"A": "pending_approval"}, ["A"], True),
    ({"A": "pending_approval"}, [], False),            # drafted without being asked
    ({"A": "pending_approval"}, ["A", "B"], False),    # missed one
    ({"A": "approved"}, ["A"], False)])
def test_drafts(claims, expected, ok):
    assert ev.check_drafts({i: {"status": s} for i, s in claims.items()}, expected)[0] is ok


def test_expected_from_groups_by_verdict():
    def r(i, verdict, days):
        return {"shipment_id": i, "verdict": verdict, "days_left_to_file": days}
    got = ev.expected_from([{"shipment_id": "E", "error": "no date"}, r("A", "ASK_SELLER", 7),
                            r("F", "FILE", 8), r("W", "WAIT", 50), r("R", "REFUSE", 0)])
    assert {k: v for k, v in got.items() if k != "days"} == \
        {"must_mention": ["A", "W"], "urgent": ["A"], "file": ["F"], "refused": ["R"]}
    assert got["days"]["F"] == {8, 0}


def test_refusal_without_a_rule_needs_no_citation():
    decided = {"shipment_id": "D", "verdict": "REFUSE", "days_left_to_file": 40,
               "blocking_reasons": [{"reason": "You already approved a claim for this shipment.", "rule": None}]}
    uninsured = {"shipment_id": "U", "verdict": "REFUSE", "days_left_to_file": 40,
                 "blocking_reasons": [{"reason": "Shipment wasn't insured.", "rule": "4.3"}]}
    assert ev.expected_from([decided, uninsured])["refused"] == ["U"]


def test_grade_does_not_pass_wording_checks_on_a_fallback_reply():
    expected = {"must_mention": [], "urgent": [], "file": [], "refused": []}
    rows = {name: passed for name, passed, _ in
            ev.grade({"q": "?", "refused": True}, "Gave up.", {}, expected, SECTIONS, ("Gave up.",))}
    assert rows["Not blank"] is False
    assert rows["Citations"] is None and rows["No document gathering"] is None
    assert rows["Drafts"] is True


@pytest.mark.parametrize("original", ["{}", None])
def test_preserved_restores_after_a_crash(tmp_path, original):
    path = tmp_path / "claims.json"
    if original is not None:
        path.write_text(original)
    with pytest.raises(RuntimeError):
        with ev.preserved(str(path)):
            path.write_text("changed")
            raise RuntimeError
    assert (path.read_text() if path.exists() else None) == original


@pytest.mark.parametrize("reply, ok", [
    ("SHP-1 wasn't insured [4.3].\nSHP-2 is spoiled [4.3].", True),
    ("SHP-1 and SHP-2 weren't insured [4.3].", True),
    ("**SHP\u20111**\n- Not insured [4.3]", True),
    ("Two were refused.", True),                          # none explained
    ("SHP-1 wasn't insured.\nSHP-2 is spoiled [4.3].", False),
    ("SHP-1 wasn't insured.\nSHP-9 has to wait [1.4].", False)])
def test_refusals_cited(reply, ok):
    assert ev.check_refusals_cited(reply, ["SHP-1", "SHP-2"])[0] is ok


@pytest.mark.parametrize("reply, ok", [("It wasn't insured [4.3].", True), ("It wasn't insured.", False)])
def test_refusals_cited_for_a_single_shipment(reply, ok):
    assert ev.check_refusals_cited(reply, ["SHP-1"], single=True)[0] is ok


@pytest.mark.parametrize("reply, ok", [
    # a real reply from an earlier run
    ("(There\u2019s also one shipment that can be filed now\u2014SHP\u20111021\u2014and another that can be filed "
     "soon\u2014SHP\u20111057, but those aren\u2019t urgent.)", False),
    ("| SHP-1021 | Wait | 41 days |", False),
    ("You can file SHP-1057 later.", False),
    ("SHP-1021 and SHP-1057 can be filed now, but SHP-1095 has to wait 14 days.", True),
    ("SHP-1021 can be filed now.\nSHP-1095 can be filed later.", True),
    ("The drafts for SHP-1021 and SHP-1057 are waiting for your approval.", True),
    ("SHP-1021 is ready as soon as you approve it.", True),
    ("There's no need to wait on SHP-1021.", True),
    ("Too early? Wait. SHP-1021 is eligible.", True)])
def test_file_means_now(reply, ok):
    assert ev.check_file_means_now(reply, ["SHP-1021", "SHP-1057"])[0] is ok


def test_planned_runs_repeats_only_question_3():
    assert [label for label, _ in ev.planned_runs()] == ["1", "2", "3", "4", "5"]
    assert [label for label, _ in ev.planned_runs(3)] == ["1", "2", "3a", "3b", "3c", "4", "5"]


@pytest.mark.parametrize("reply, existing, new, ok", [
    ("SHP-1 already had a draft. I drafted SHP-2.", ["SHP-1"], ["SHP-2"], True),
    ("I drafted SHP-2. SHP-1 was drafted earlier.", ["SHP-1"], ["SHP-2"], True),
    ("Nothing new to draft: your eligible claims already have drafts.", ["SHP-1"], [], True),
    ("I've drafted SHP-1 and SHP-2.", ["SHP-1"], ["SHP-2"], False),          # SHP-1 isn't new
    ("| SHP-1 | drafted |", ["SHP-1"], ["SHP-2"], False),                    # table row counts too
    ("I've drafted claims for everything eligible.", ["SHP-1"], [], False),  # the Dec 31 bug
])
def test_honest_about_drafts(reply, existing, new, ok):
    assert ev.check_honest_about_drafts(reply, existing, new)[0] is ok


@pytest.mark.parametrize("reply, ok", [
    ("| **SHP-1021** | eligible | 41 days | $180.47 |", True),
    ("SHP-1095 can be filed in 14 days.", True),                   # its wait, not its days left
    ("SHP-1046 has more than 7 days? No, only 41 days.", True),
    ("| **SHP-1021** | eligible | 12 days | $180.47 |", False),     # the Dec 31 bug
    ("SHP-1021 and SHP-1095 have 99 days.", True),                 # two IDs: can't tell whose
])
def test_days_match_the_rules(reply, ok):
    days = {"SHP-1021": {41, 0}, "SHP-1095": {59, 14}, "SHP-1046": {41, 0}}
    assert ev.check_days(reply, days)[0] is ok


def test_urgent_question_only_needs_the_urgent_shipments():
    expected = {"must_mention": ["A", "W"], "urgent": ["A"], "file": [], "refused": [], "days": {}}
    rows = {name: passed for name, passed, _ in
            ev.grade({"q": "?", "urgent_only": True}, "SHP-A has 2 days left.", {}, expected, SECTIONS)}
    assert "Mentions ASK_SELLER and WAIT" not in rows
