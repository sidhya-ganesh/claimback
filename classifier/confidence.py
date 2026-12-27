"""How confident is DistilBERT when it's right vs. wrong? Uses val only."""
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))
from train_and_compare import load, batches, get_device, OUT
from transformers import AutoTokenizer, AutoModelForSequenceClassification

dev = get_device()
tok = AutoTokenizer.from_pretrained(OUT)
model = AutoModelForSequenceClassification.from_pretrained(OUT).to(dev).eval()
texts, truth = load("notes_val")

conf, pred = [], []
with torch.no_grad():
    for enc, _ in batches(texts, [0] * len(texts), tok, 32, False):
        probs = model(**{k: v.to(dev) for k, v in enc.items()}).logits.softmax(-1).cpu()
        c, p = probs.max(-1)
        conf += c.tolist(); pred += p.tolist()

right = [c for c, p, t in zip(conf, pred, truth) if p == t]
wrong = [c for c, p, t in zip(conf, pred, truth) if p != t]
print(f"avg confidence when right: {sum(right)/len(right):.2f}  ({len(right)} notes)")
print(f"avg confidence when wrong: {sum(wrong)/len(wrong):.2f}  ({len(wrong)} notes)\n")

print("threshold  sent to LLM  accuracy on the rest")
for th in [0.8, 0.9, 0.95, 0.97, 0.98, 0.99]:
    kept = [(p, t) for c, p, t in zip(conf, pred, truth) if c >= th]
    acc = sum(p == t for p, t in kept) / len(kept) if kept else 0
    print(f"  {th:.2f}      {1 - len(kept)/len(texts):>5.0%}        {acc:.1%}")