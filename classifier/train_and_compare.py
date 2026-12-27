import json, time, random
from pathlib import Path

import numpy as np
import torch
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, f1_score, classification_report,
                             confusion_matrix, ConfusionMatrixDisplay)
from transformers import AutoTokenizer, AutoModelForSequenceClassification

LABELS = ["lost", "damaged", "missing_contents", "perishable_spoiled", "not_a_claim"]
L2I = {l: i for i, l in enumerate(LABELS)}
SEED = 42
MODEL_NAME = "distilbert-base-uncased"
OUT = Path("models/distilbert-notes")
REPORTS = Path("reports")


def load(name):
    rows = [json.loads(line) for line in open(f"data/{name}.jsonl") if line.strip()]
    return [r["text"] for r in rows], [L2I[r["label"]] for r in rows]


def set_seed():
    random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)


def report(name, y_true, y_pred, secs_per_note):
    acc = accuracy_score(y_true, y_pred)
    f1 = f1_score(y_true, y_pred, average="macro")
    print(f"\n=== {name} ===  accuracy {acc:.3f}  macro F1 {f1:.3f}  {secs_per_note*1000:.1f} ms/note")
    print(classification_report(y_true, y_pred, labels=range(len(LABELS)),
                                target_names=LABELS, digits=3, zero_division=0))
    cm = confusion_matrix(y_true, y_pred, labels=range(len(LABELS)))
    ConfusionMatrixDisplay(cm, display_labels=LABELS).plot(xticks_rotation=45, colorbar=False)
    plt.title(name); plt.tight_layout()
    REPORTS.mkdir(exist_ok=True)
    plt.savefig(REPORTS / f"confusion_{name}.png", dpi=150); plt.close()
    return {"model": name, "accuracy": round(acc, 3), "macro_f1": round(f1, 3),
            "ms_per_note": round(secs_per_note * 1000, 1)}


# ---------- Baseline: TF-IDF + logistic regression ----------
def tfidf(train, test):
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    clf = LogisticRegression(max_iter=2000, C=5)
    clf.fit(vec.fit_transform(train[0]), train[1])
    start = time.time()
    pred = clf.predict(vec.transform(test[0]))
    return pred, (time.time() - start) / len(test[0])


# ---------- DistilBERT ----------
def get_device():
    return torch.device("mps") if torch.backends.mps.is_available() else torch.device("cpu")


def batches(texts, labels, tok, size, shuffle):
    idx = list(range(len(texts)))
    if shuffle:
        random.shuffle(idx)
    for i in range(0, len(idx), size):
        b = idx[i:i + size]
        enc = tok([texts[j] for j in b], truncation=True, max_length=128,
                  padding=True, return_tensors="pt")
        yield enc, torch.tensor([labels[j] for j in b])


def predict(model, tok, texts, dev):
    model.eval()
    preds = []
    with torch.no_grad():
        for enc, _ in batches(texts, [0] * len(texts), tok, 32, False):
            out = model(**{k: v.to(dev) for k, v in enc.items()})
            preds += out.logits.argmax(-1).cpu().tolist()
    return preds


def train_distilbert(train, val, epochs=5, lr=5e-5):
    dev = get_device()
    print("device:", dev)
    tok = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_NAME, num_labels=len(LABELS)).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr)
    best, start = -1, time.time()
    for ep in range(1, epochs + 1):
        model.train()
        for enc, y in batches(train[0], train[1], tok, 16, True):
            out = model(**{k: v.to(dev) for k, v in enc.items()}, labels=y.to(dev))
            out.loss.backward(); opt.step(); opt.zero_grad()
        f1 = f1_score(val[1], predict(model, tok, val[0], dev), average="macro")
        print(f"epoch {ep}: val macro F1 {f1:.3f}")
        if f1 > best:                      # keep the best epoch, chosen on val only
            best = f1
            model.save_pretrained(OUT); tok.save_pretrained(OUT)
    print(f"training took {time.time() - start:.0f}s, best val macro F1 {best:.3f}")
    model = AutoModelForSequenceClassification.from_pretrained(OUT).to(dev)
    return model, tok, dev


if __name__ == "__main__":
    set_seed()
    train, val, test = load("notes_train"), load("notes_val"), load("notes_test")
    
    extra = load("notes_train_extra")
    train = (train[0] + extra[0], train[1] + extra[1])
    print(f"training on {len(train[0])} notes ({len(extra[0])} extra)")
    results = []

    pred, secs = tfidf(train, test)
    results.append(report("tfidf", test[1], pred, secs))

    model, tok, dev = train_distilbert(train, val)

    val_pred = predict(model, tok, val[0], dev)
    print("\nVal mistakes:")
    for text, true, guess in zip(val[0], val[1], val_pred):
        if true != guess:
            print(f"  true={LABELS[true]:<18} guess={LABELS[guess]:<18} {text[:90]}")
   
   
    start = time.time()
    pred = predict(model, tok, test[0], dev)
    results.append(report("distilbert", test[1], pred, (time.time() - start) / len(test[0])))

    json.dump(results, open(REPORTS / "results.json", "w"), indent=2)
    print("\nSummary:")
    for r in results:
        print(r)