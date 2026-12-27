"""Router: DistilBERT labels every note. Notes it's less than 95% sure about
go to the LLM. Threshold chosen on val. Measured once on test.
Reuses the LLM's saved test labels, so it makes no new Groq calls."""
import json, sys, time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))
from train_and_compare import L2I, load, batches, get_device, report, OUT, REPORTS
from transformers import AutoTokenizer, AutoModelForSequenceClassification

THRESHOLD = 0.95                                   # picked on val, not test

dev = get_device()
tok = AutoTokenizer.from_pretrained(OUT)
model = AutoModelForSequenceClassification.from_pretrained(OUT).to(dev).eval()
texts, truth = load("notes_test")

# 1. DistilBERT labels every note, with a confidence score
conf, bert = [], []
start = time.time()
with torch.no_grad():
    for enc, _ in batches(texts, [0] * len(texts), tok, 32, False):
        probs = model(**{k: v.to(dev) for k, v in enc.items()}).logits.softmax(-1).cpu()
        c, p = probs.max(-1)
        conf += c.tolist(); bert += p.tolist()
bert_secs = (time.time() - start) / len(texts)

# 2. The LLM's saved labels for the same notes, in the same order
cache = json.load(open(REPORTS / "llm_preds.json"))
llm = [L2I.get(l, L2I["not_a_claim"]) for k in sorted(cache, key=int) for l in cache[k]["labels"]]
llm_secs = sum(b["secs"] for b in cache.values()) / len(texts)
llm_cost_per_1k = json.load(open(REPORTS / "llm_results.json"))["cost_per_1000_notes_usd"]

# 3. Route: keep DistilBERT's answer if it's sure enough, otherwise use the LLM's
final, kept, sent = [], [], []
for c, b, l, t in zip(conf, bert, llm, truth):
    if c >= THRESHOLD:
        final.append(b); kept.append(b == t)
    else:
        final.append(l); sent.append(l == t)

share = len(sent) / len(texts)
result = report("router", truth, final, bert_secs + llm_secs * share)
result["sent_to_llm"] = round(share, 3)
result["cost_per_1000_notes_usd"] = round(llm_cost_per_1k * share, 4)

print(f"DistilBERT kept {len(kept)} notes: {sum(kept)/len(kept):.1%} right")
print(f"LLM got {len(sent)} notes ({share:.0%}): {sum(sent)/len(sent):.1%} right")
json.dump(result, open(REPORTS / "router_results.json", "w"), indent=2)
print(result)