"""Tests for the agent loop with a scripted model. No API key or network needed."""
import sys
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


def message(content=None, tool=None):
    calls = [SimpleNamespace(id="1", function=SimpleNamespace(name=tool, arguments="{}"))] if tool else None
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=calls))])


@pytest.fixture
def run(monkeypatch):
    """Runs one tool call that returns tool_result, then the model's final reply."""
    def _run(tool_result, reply):
        create = MagicMock(side_effect=[message(tool="check_all_problem_shipments"), message(reply)])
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
])
def test_citations_use_square_brackets(script, reply, expected):
    assert script(message(reply))[0] == expected


@pytest.mark.parametrize("reply", [
    "(receipt or invoice)", "($4.30)", "(180.47)", "(4.3 lbs)", "(14 days)", "(2)", "(SHP-1006)", "(1.2.3.4)"])
def test_other_parentheses_are_left_alone(script, reply):
    assert script(message(reply))[0] == reply
