"""The saved-labels path of the note classifier. Never loads PyTorch or calls the LLM."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "classifier"))
import predict


def test_saved_label_is_used_without_any_model(monkeypatch):
    saved = {"box arrived crushed": {"label": "damaged", "confidence": 0.99, "source": "distilbert"}}
    monkeypatch.setattr(predict, "_saved_labels", lambda: saved)
    monkeypatch.setattr(predict, "_bert", lambda: (_ for _ in ()).throw(AssertionError("loaded DistilBERT")))
    predict.classify_note.cache_clear()

    assert predict.classify_note("  box arrived crushed ")["label"] == "damaged"


def test_blank_note_has_no_label():
    assert predict.classify_note("   ")["label"] is None
