"""Tests for the agent loop with a scripted model. No API key or network needed."""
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
        monkeypatch.setattr(agent, "log_event", MagicMock())
        return agent.run_agent("question", "seller_test")
    return _run


@pytest.mark.parametrize("blank", [None, "", "  "])
def test_blank_model_reply_is_never_returned(run, blank):
    answer = run({"count": 0, "results": []}, blank)

    assert answer == agent.INCOMPLETE
