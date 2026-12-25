"""Tests for the agent loop with a scripted model. No API key or network needed."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

with patch.dict(sys.modules, {"groq": MagicMock(), "tools": MagicMock(), "dotenv": MagicMock()}):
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
        log = MagicMock(side_effect=lambda *args: logged.append(json.dumps(args[3])))
        monkeypatch.setattr(agent, "log_event", log)
        logged = []
        answer = agent.run_agent("question", "seller_test")
        sent = [m["content"] for m in create.call_args.kwargs["messages"]
                if isinstance(m, dict) and m["role"] == "tool"]
        return answer, sent[0], logged[0]
    return _run


def test_note_is_always_shown_even_if_the_model_ignores_it(run):
    result = {"count": 3, "results": [{"shipment_id": "A", "note": "Check the destination."},
                                      {"shipment_id": "B"},
                                      {"shipment_id": "C", "note": "Check the destination."}]}

    answer, sent_to_model, logged = run(result, "You can file for A.")

    assert answer == "You can file for A.\n\nNote for A, C: Check the destination."
    assert "note" not in sent_to_model
    assert "Check the destination." in logged       # the audit log keeps the full result


def test_note_from_a_single_check_is_shown(run):
    answer, _, _ = run({"shipment_id": "A", "note": "Check the destination."}, "No.")

    assert answer.endswith("Note for A: Check the destination.")


def test_rule_search_results_are_not_treated_as_checks(run):
    answer, _, _ = run({"results": ["a rule that contains the word note"]}, "Answer.")

    assert answer == "Answer."


@pytest.mark.parametrize("blank", [None, "", "  "])
def test_blank_model_reply_is_never_returned(run, blank):
    answer, _, _ = run({"count": 0, "results": []}, blank)

    assert answer == agent.INCOMPLETE


def test_note_on_a_draft_is_shown(run):
    claim = {"shipment_id": "A", "note": "Check the destination."}

    answer, sent_to_model, _ = run({"drafted": True, "claim": claim}, "Drafted.")

    assert answer == "Drafted.\n\nNote for A: Check the destination."
    assert "note" not in sent_to_model
