import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # project root, where tools.py is
import os
os.environ["CLAIMBACK_STORAGE"] = "json"     # tests never touch the real database
os.environ["CLAIMBACK_AUTH"] = "header"     # tests never use Clerk auth


@pytest.fixture(autouse=True)
def no_note_classifier(monkeypatch):
    """Unit tests never load DistilBERT or call Groq. Tests about notes patch this themselves."""
    tools = sys.modules.get("tools")          # only patch if a test file already imported tools
    if tools is not None:
        monkeypatch.setattr(tools, "classify_note",
                            lambda text, use_llm=True: {"label": None, "confidence": 0.0, "source": None})