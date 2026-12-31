"""Tests for the agent loop with a scripted model. No API key or network needed."""
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import groq
import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

with patch.dict(sys.modules, {"tools": MagicMock(), "dotenv": MagicMock()}), patch("groq.Groq"):
    import agent


@pytest.fixture(autouse=True)
def fixed_date(monkeypatch):
    monkeypatch.setenv("CLAIMBACK_TODAY", "2026-12-25")


def message(content=None, tool=None, finish_reason="stop", arguments="{}"):
    calls = [SimpleNamespace(id="1", function=SimpleNamespace(name=tool, arguments=arguments))] if tool else None
    choice = SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=calls), finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice], usage=SimpleNamespace(completion_tokens=5))


@pytest.fixture
def run(monkeypatch):
    """Runs one tool call that returns tool_result, then the model's final reply."""
    def _run(tool_result, reply):
        create = MagicMock(side_effect=[message(tool="check_all_problem_shipments"), message(reply), message(reply)])
        monkeypatch.setattr(agent.client.chat.completions, "create", create)
        monkeypatch.setattr(agent, "dispatch", lambda *args: tool_result)
        monkeypatch.setattr(agent, "log_event", MagicMock())
        return agent.run_agent("question", "seller_test")
    return _run


@pytest.mark.parametrize("blank", [None, "", "  "])
def test_blank_model_reply_is_never_returned(run, blank):
    answer = run({"count": 0, "results": []}, blank)

    assert answer == agent.INCOMPLETE


REQUEST = httpx.Request("POST", "https://groq.test")


@pytest.mark.parametrize("error, expected", [
    (groq.RateLimitError("limit", response=httpx.Response(429, request=REQUEST), body=None), agent.RATE_LIMITED),
    (groq.InternalServerError("down", response=httpx.Response(500, request=REQUEST), body=None), agent.UNAVAILABLE),
    (groq.APITimeoutError(request=REQUEST), agent.UNAVAILABLE),
])
@pytest.mark.parametrize("after_tool_call", [False, True])
def test_groq_errors_return_a_clear_message(monkeypatch, error, expected, after_tool_call):
    replies = [message(tool="check_all_problem_shipments")] if after_tool_call else []
    monkeypatch.setattr(agent.client.chat.completions, "create", MagicMock(side_effect=replies + [error]))
    monkeypatch.setattr(agent, "dispatch", lambda *args: {"count": 0, "results": []})
    monkeypatch.setattr(agent, "log_event", MagicMock())

    assert agent.run_agent("question", "seller_test") == expected


# Rejected tool calls
def rejection(nested=True):
    error = {"message": "attempted to call tool 'check_eligibility...' which was not in request.tools",
             "code": "tool_use_failed"}
    return groq.BadRequestError("rejected", response=httpx.Response(400, request=REQUEST),
                                body={"error": error} if nested else error)


@pytest.fixture
def script(monkeypatch):
    """Runs the agent against scripted model replies; returns its answer and the mocked model call."""
    def _script(*replies):
        create = MagicMock(side_effect=list(replies))
        monkeypatch.setattr(agent.client.chat.completions, "create", create)
        monkeypatch.setattr(agent, "log_event", MagicMock())
        return agent.run_agent("question", "seller_test"), create
    return _script


@pytest.mark.parametrize("nested", [True, False])
def test_rejected_tool_call_is_sent_back_and_retried(script, nested):
    answer, create = script(rejection(nested), message("All good."))

    assert answer == "All good."
    sent = create.call_args.kwargs["messages"][-1]["content"]
    assert "check_eligibility..." in sent and "check_all_problem_shipments" in sent


def test_unknown_tool_is_sent_back_and_retried(script):
    answer, create = script(message(tool="made_up"), message("All good."))

    assert answer == "All good."
    assert "Unknown tool" in create.call_args.kwargs["messages"][-1]["content"]


@pytest.mark.parametrize("first", [rejection(), message(tool="made_up")])
@pytest.mark.parametrize("second", [rejection(), message(tool="made_up")])
def test_second_bad_tool_call_gives_an_accurate_message(script, first, second):
    answer, create = script(first, second)

    assert answer == "Something went wrong checking your shipments. Please try again."
    assert create.call_count == 2


def test_other_bad_requests_are_not_retried(script):
    error = groq.BadRequestError("too long", response=httpx.Response(400, request=REQUEST),
                                 body={"error": {"message": "too long", "code": "context_length_exceeded"}})
    answer, create = script(error)

    assert answer == agent.UNAVAILABLE
    assert create.call_count == 1


# Citations
@pytest.mark.parametrize("reply, expected", [
    ("Not insured (4.3).", "Not insured [4.3]."),
    ("File online (1.5.1).", "File online [1.5.1]."),
    ("Too late 【1.4】 and (4.3)", "Too late [1.4] and [4.3]"),
    ("Already right [4.3]", "Already right [4.3]"),
    ("Proof of value \u2013 rule 3.2.", "Proof of value \u2013 rule [3.2]."),
    ("Proof of value \u2014 3.2", "Proof of value \u2014 [3.2]"),
    ("Proof of value - 3.2", "Proof of value - [3.2]"),
    ("See Section 1.5.1 online", "See Section [1.5.1] online"),
    ("Not insured (4.3 covers this)", "Not insured ([4.3] covers this)"),
    ("Missing two (rules 3.1 and 2.0)", "Missing two [3.1] and [2.0]"),
    ("Missing two (3.1, 2.0)", "Missing two [3.1], [2.0]"),
    ("Already right: rule [4.3] \u2013 [1.4]", "Already right: rule [4.3] \u2013 [1.4]"),
    ("Special spaces (rule\u00a03.1) (rule\u202f4.3)", "Special spaces [3.1] [4.3]"),
    ("Find the receipt (rule 3.1) or (Rule 1.5.1)", "Find the receipt [3.1] or [1.5.1]"),
])
def test_citations_use_square_brackets(script, reply, expected):
    assert script(message(reply))[0] == expected


@pytest.mark.parametrize("reply", [
    "(receipt or invoice)", "($4.30)", "(180.47)", "(4.3 lbs)", "(14 days)", "(2)", "(SHP-1006)", "(1.2.3.4)",
    "Weight - 2.5 lbs", "Up \u2013 2.5%", "1.5-2.5", "1.5\u20132.5", "$180.47 - $4.30", "SHP-1006", "Version 3.2"])
def test_other_parentheses_are_left_alone(script, reply):
    assert script(message(reply))[0] == reply


# Shipments that have to wait
@pytest.fixture
def shipments(monkeypatch):
    check = MagicMock(return_value={"count": 3, "results": [
        {"shipment_id": "SHP-1", "error": "mailing_date is missing"},
        {"shipment_id": "SHP-2", "verdict": "REFUSE", "wait_days": 11, "blocking_reasons": []},
        {"shipment_id": "SHP-3", "verdict": "WAIT", "wait_days": 14}]})
    monkeypatch.setattr(agent, "check_all_problem_shipments", check)
    monkeypatch.setattr(agent, "list_problem_shipments", lambda seller_id: {"count": 3, "shipments": []})
    monkeypatch.setattr(agent, "today", lambda: date(2026, 12, 25))
    return check


@pytest.mark.parametrize("tool", ["check_all_problem_shipments", "list_problem_shipments"])
def test_waiting_shipment_is_added_with_its_date(script, shipments, tool):
    answer, _ = script(message(tool=tool), message("Nothing is urgent."))

    assert answer == ("Nothing is urgent.\n\n**Too early to file:**\n"
                      "- SHP-3 can be filed starting January 8, 2027 [1.4].")
    shipments.assert_called_with("seller_test")


@pytest.mark.parametrize("reply", ["SHP-3 has to wait.", "**SHP\u20113** has to wait."])
def test_waiting_shipment_is_not_repeated(script, shipments, reply):
    assert script(message(tool="check_all_problem_shipments"), message(reply))[0] == reply


def test_similar_id_does_not_count_as_a_mention(script, shipments):
    answer, _ = script(message(tool="check_all_problem_shipments"), message("SHP-30 is fine."))

    assert "- SHP-3 can be filed" in answer


def test_nothing_is_added_without_an_overview(script, shipments):
    assert script(message("Claims take time."))[0] == "Claims take time."


# Blank replies
def test_blank_reply_logs_the_finish_reason(script):
    script(message("", finish_reason="length"), message("Done."))

    seller, event, _, details = next(
        c.args for c in agent.log_event.call_args_list if c.args[1] == "blank_reply")
    assert (seller, event) == ("seller_test", "blank_reply")
    assert details["finish_reason"] == "length" and details["completion_tokens"] == 5

def test_blank_reply_is_retried_once_with_more_room(script):
    answer, create = script(message(""), message("Done."))

    assert answer == "Done."
    first, second = create.call_args_list
    assert first.kwargs["reasoning_effort"] == "low"
    assert first.kwargs["max_completion_tokens"] == 4096
    assert second.kwargs["max_completion_tokens"] == 8192


def test_second_blank_reply_gives_up(script):
    answer, create = script(message(""), message(""))

    assert answer == agent.INCOMPLETE
    assert create.call_count == 2


# Rules for refused shipments
def refusal(shipment_id, rule="4.3"):
    return {"shipment_id": shipment_id, "verdict": "REFUSE", "wait_days": 0,
            "blocking_reasons": [{"reason": "Shipment wasn't insured.", "rule": rule}]}


@pytest.fixture
def ask(script, monkeypatch):
    """The agent's answer when the model runs one check, gets these results, then replies."""
    def _ask(tool, results, reply):
        monkeypatch.setattr(agent, "dispatch",
                            lambda *args: results[0] if tool == "check_eligibility" else {"results": results})
        monkeypatch.setattr(agent, "check_all_problem_shipments", lambda seller_id: {"results": results})
        return script(message(tool=tool), message(reply))[0]
    return _ask


@pytest.mark.parametrize("reply", ["SHP-1 wasn't insured.", "SHP\u20111 wasn't insured.", "It wasn't insured."])
def test_uncited_refusal_gets_its_rule(ask, reply):
    assert ask("check_eligibility", [refusal("SHP-1")], reply) == (
        reply + "\n\n**Rules behind this:**\n- SHP-1: Shipment wasn't insured [4.3].")


@pytest.mark.parametrize("reply", ["SHP-1 wasn't insured [4.3].", "**SHP-1**\n- Not insured (4.3)"])
def test_cited_refusal_is_not_repeated(ask, reply):
    assert "Rules behind this" not in ask("check_eligibility", [refusal("SHP-1")], reply)


def test_refusal_without_a_rule_adds_nothing(ask):
    assert ask("check_eligibility", [refusal("SHP-1", rule=None)], "SHP-1 has a claim.") == "SHP-1 has a claim."


def test_general_reply_only_adds_rules_for_uncited_refusals_it_names(ask):
    answer = ask("check_all_problem_shipments", [refusal("SHP-1"), refusal("SHP-2"), refusal("SHP-3")],
                 "SHP-1 wasn't insured [4.3].\nSHP-2 wasn't insured.\nThree were refused.")

    assert answer.endswith("**Rules behind this:**\n- SHP-2: Shipment wasn't insured [4.3].")

def test_extra_room_is_only_for_the_retry(script):
    answer, create = script(message(""), message(tool="made_up"), message("Done."))

    assert answer == "Done."
    calls = create.call_args_list
    assert [c.kwargs["max_completion_tokens"] for c in calls] == [4096, 8192, 4096]
    assert all(c.kwargs["reasoning_effort"] == "low" for c in calls)


def test_wants_draft_all():
    from agent import wants_draft_all
    assert wants_draft_all("Draft claims for everything I can file.")
    assert wants_draft_all("Draft claims for everything that's eligible.")
    assert not wants_draft_all("Draft a claim for SHP-1006.")
    assert not wants_draft_all("Which of my shipments can I file claims for?")

# Too many single checks, and the round limit
def check(shipment_id):
    return message(tool="check_eligibility", arguments=json.dumps({"shipment_id": shipment_id}))


@pytest.fixture
def records(monkeypatch):
    """Five problem shipments that can be filed, and SHP-9, which was delivered. Returns the check_all mock."""
    ids = [f"SHP-{n}" for n in range(1, 6)]

    def result(shipment_id):
        verdict = "FILE" if shipment_id in ids else "REFUSE"
        return {"shipment_id": shipment_id, "verdict": verdict, "blocking_reasons": []}

    check_all = MagicMock(side_effect=lambda seller_id: {"count": 5, "results": [result(i) for i in ids]})
    monkeypatch.setattr(agent, "check_all_problem_shipments", check_all)
    monkeypatch.setattr(agent, "check_eligibility", lambda shipment_id, seller_id: result(shipment_id))
    monkeypatch.setattr(agent, "list_problem_shipments",
                        lambda seller_id: {"count": 5, "shipments": [{"shipment_id": i} for i in ids]})
    monkeypatch.setattr(agent, "draft_claim",
                        lambda shipment_id, seller_id: {"drafted": True, "claim": {"shipment_id": shipment_id}})
    monkeypatch.setattr(agent, "draft_all_fileable", lambda seller_id: {
        "drafted": [{"shipment_id": i} for i in ids], "already_drafted": []})
    return check_all


def last_tool_result(create):
    return json.loads([m for m in create.call_args.kwargs["messages"]
                       if isinstance(m, dict) and m["role"] == "tool"][-1]["content"])


def test_three_single_checks_run_normally(script, records):
    _, create = script(check("SHP-1"), check("SHP-2"), check("SHP-3"), message("Done."))

    assert last_tool_result(create)["shipment_id"] == "SHP-3"
    records.assert_not_called()


def test_fourth_single_check_becomes_a_check_of_everything(script, records):
    _, create = script(check("SHP-1"), check("SHP-2"), check("SHP-3"), check("SHP-4"), message("Done."))

    result = last_tool_result(create)
    assert result["count"] == 5 and "requested" not in result
    records.assert_called_with("seller_test")
    _, tool, args, _ = next(
        c.args for c in agent.log_event.call_args_list if c.args[1] == "check_all_problem_shipments")
    assert (tool, args) == ("check_all_problem_shipments", {"instead_of_checking": "SHP-4"})


def test_swapped_check_still_answers_for_a_delivered_shipment(script, records):
    _, create = script(check("SHP-1"), check("SHP-2"), check("SHP-3"), check("SHP-9"), message("Done."))

    assert last_tool_result(create)["requested"]["shipment_id"] == "SHP-9"


def test_round_limit_says_what_was_checked_and_drafted(script, records):
    draft = message(tool="draft_claim", arguments='{"shipment_id": "SHP-2"}')
    other = [message(tool="search_rules", arguments='{"query": "x"}')] * 6
    agent.search_rules.return_value = {"results": []}

    answer, _ = script(check("SHP-1"), draft, *other)

    assert answer == ("I ran out of steps before finishing. Checked: SHP-1, SHP-2. "
                      "Not checked: SHP-3, SHP-4, SHP-5. Drafts saved for your approval: SHP-2.")


def test_round_limit_after_drafting_everything(script, records):
    answer, _ = script(*[message(tool="draft_all_fileable")] + [message(tool="list_problem_shipments")] * 7)

    everything = "SHP-1, SHP-2, SHP-3, SHP-4, SHP-5"
    assert answer.endswith(f"Checked: {everything}. Not checked: none. Drafts saved for your approval: {everything}.")


def test_model_cannot_choose_a_seller_or_approve():
    assert "seller_id" not in json.dumps(agent.TOOLS)
    assert "approve_claim" not in agent.TOOL_NAMES
    assert "draft_all_fileable" in agent.TOOL_NAMES


@pytest.mark.parametrize("reply, expected", [
    ("Status: Ask the seller for missing documents", "Status: You need missing documents"),
    ("Ask the seller to confirm the record.", "Please confirm the record."),
    ("The seller's note says it was lost.", "Your note says it was lost."),
    ("We need the seller to check.", "We need you to check."),
    ("You can file this one.", "You can file this one."),
    ("but the seller\u2019s note says there was a problem", "but your note says there was a problem"),
    ("| SHP-1 | missing_contents | pending_approval |", "| SHP-1 | missing contents | waiting for your approval |"),
])
def test_reply_talks_to_the_seller_as_you(reply, expected):
    assert agent.in_seller_voice(reply) == expected
