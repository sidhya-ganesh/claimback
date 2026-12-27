"""Label one seller note: DistilBERT first, the LLM only if it's under 95% sure."""
import json, os
from functools import lru_cache
from pathlib import Path

LABELS = ["lost", "damaged", "missing_contents", "perishable_spoiled", "not_a_claim"]
MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "distilbert-notes"
THRESHOLD = 0.95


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
    import torch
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