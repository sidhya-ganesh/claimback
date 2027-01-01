"""Label one seller note. Notes labeled ahead of time (data/note_labels.json) are read from that file,
so the server never needs PyTorch for them. Otherwise DistilBERT first, the LLM only if it's under 95% sure,
and the LLM alone when PyTorch isn't installed (as on the production server)."""
import json, os
from functools import lru_cache
from pathlib import Path

LABELS = ["lost", "damaged", "missing_contents", "perishable_spoiled", "not_a_claim"]
MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "distilbert-notes"
THRESHOLD = 0.95
LABELS_FILE = Path(__file__).resolve().parent.parent / "data" / "note_labels.json"


@lru_cache(maxsize=1)
def _saved_labels():
    """Labels made on my laptop by label_notes.py, keyed by the note's text."""
    try:
        return json.loads(LABELS_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@lru_cache(maxsize=1)
def _bert():
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    dev = torch.device("mps") if torch.backends.mps.is_available() else torch.device("cpu")
    tok = AutoTokenizer.from_pretrained(MODEL_DIR)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL_DIR).to(dev).eval()
    return tok, model, dev


def _ask_llm(text):
    from groq import Groq
    from llm_baseline import SYSTEM, MODEL       # same labeling rules as the baseline
    client = Groq(api_key=os.environ["GROQ_API_KEY"], max_retries=0)
    r = client.chat.completions.create(
        model=MODEL, temperature=0, reasoning_effort="low", max_completion_tokens=4096,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": f"Label this note. Reply in json.\n1. {text}"}])
    label = json.loads(r.choices[0].message.content)["labels"][0]
    return label if label in LABELS else None


@lru_cache(maxsize=2048)
def classify_note(text, use_llm=True):
    """Returns {"label", "confidence", "source"}. source is "distilbert" or "llm"."""
    if not text or not text.strip():
        return {"label": None, "confidence": 0.0, "source": None}
    saved = _saved_labels().get(text.strip())
    if saved:
        return saved
    try:
        import torch
    except ImportError:                           # production: no PyTorch, so the LLM labels new notes
        if not use_llm:
            return {"label": None, "confidence": 0.0, "source": None}
        try:
            # confidence 0: an LLM-only label never flags a missed claim, which needs 0.95
            return {"label": _ask_llm(text), "confidence": 0.0, "source": "llm"}
        except Exception as e:
            return {"label": None, "confidence": 0.0, "source": None, "llm_error": type(e).__name__}
    tok, model, dev = _bert()
    enc = tok(text, truncation=True, max_length=128, return_tensors="pt")
    with torch.no_grad():
        probs = model(**{k: v.to(dev) for k, v in enc.items()}).logits.softmax(-1)[0].cpu()
    conf, idx = probs.max(-1)
    result = {"label": LABELS[idx], "confidence": round(conf.item(), 3), "source": "distilbert"}
    if result["confidence"] < THRESHOLD and use_llm:
        try:
            label = _ask_llm(text)
            if label:
                result = {"label": label, "confidence": result["confidence"], "source": "llm"}
        except Exception as e:                    # rate limit or network: keep DistilBERT's answer
            result["llm_error"] = f"{type(e).__name__}: {e}"[:300]
    return result


if __name__ == "__main__":
    for note in ["customer says the package never showed up, tracking stuck for 3 weeks",
                 "ice pack melted but the brownies were totally fine",
                 "sent 10 bracelets, buyer counted 6"]:
        print(classify_note(note), "<-", note)