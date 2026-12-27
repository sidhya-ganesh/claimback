"""LLM baseline: have the Groq model label the test notes, then score it
the same way as TF-IDF and DistilBERT. Sends 20 notes per call (5 calls)."""
import json, os, sys, time
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq, RateLimitError

sys.path.insert(0, str(Path(__file__).parent))
from train_and_compare import LABELS, L2I, load, report, REPORTS

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API_KEY"], max_retries=0)
MODEL = "openai/gpt-oss-20b"
BATCH = 20
PRICE_IN, PRICE_OUT = 0.075, 0.30           # USD per 1M tokens, Groq gpt-oss-20b
CACHE = REPORTS / "llm_preds.json"          # finished batches, so reruns don't re-spend calls

SYSTEM = """You label notes from small online sellers about USPS shipments.
Pick exactly one label per note:
- lost: the package never arrived (no delivery after weeks, carrier search found nothing, one box of a split order never came, marked delivered but never received)
- damaged: the item arrived broken, cracked, bent, warped, or with cosmetic damage like a scratch, dent or torn cover. If the main item is broken, this wins over a missing small accessory.
- missing_contents: the box arrived but some or all items weren't inside, including when the box or bag was torn and items are gone
- perishable_spoiled: food, plants or live animals arrived spoiled, melted, rotten, frozen or dead. This wins even if the box was also damaged.
- not_a_claim: nothing to claim: a delay of a few days with the item fine, a damaged box with the item fine, a melted ice pack or warm box with the food still fine, items found later, wrong item sent, buyer's remorse, or a question with no problem. If the note says the item was fine, it's not_a_claim.
Return JSON only: {"labels": ["...", "..."]} with one label per note, in order."""

def label_batch(notes):
    numbered = "\n".join(f"{i + 1}. {n}" for i, n in enumerate(notes))
    r = client.chat.completions.create(
        model=MODEL, temperature=0, reasoning_effort="low", max_completion_tokens=4096,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": f"Label these {len(notes)} notes:\n{numbered}"}])
    labels = json.loads(r.choices[0].message.content)["labels"]
    if len(labels) != len(notes):
        raise ValueError(f"got {len(labels)} labels for {len(notes)} notes")
    return labels, r.usage.prompt_tokens, r.usage.completion_tokens


if __name__ == "__main__":
    texts, truth = load("notes_test")
    REPORTS.mkdir(exist_ok=True)
    done = json.load(open(CACHE)) if CACHE.exists() else {}

    for start in range(0, len(texts), BATCH):
        key = str(start)
        if key in done:
            continue
        t = time.time()
        try:
            labels, tin, tout = label_batch(texts[start:start + BATCH])
        except RateLimitError:
            print("Rate limited. Saved finished batches; rerun later to finish.")
            break
        done[key] = {"labels": labels, "in": tin, "out": tout, "secs": time.time() - t}
        json.dump(done, open(CACHE, "w"), indent=2)
        print(f"batch {start // BATCH + 1}: {tin} in / {tout} out tokens, {done[key]['secs']:.1f}s")

    if len(done) * BATCH < len(texts) and len(done) < -(-len(texts) // BATCH):
        sys.exit("Not all batches finished yet.")

    labels = [l for k in sorted(done, key=int) for l in done[k]["labels"]]
    bad = [l for l in labels if l not in L2I]
    if bad:
        print(f"WARNING: {len(bad)} invalid labels {set(bad)}, counted as not_a_claim")
    pred = [L2I.get(l, L2I["not_a_claim"]) for l in labels]

    tin = sum(b["in"] for b in done.values())
    tout = sum(b["out"] for b in done.values())
    secs = sum(b["secs"] for b in done.values())
    cost_per_1k = (tin * PRICE_IN + tout * PRICE_OUT) / 1e6 / len(texts) * 1000

    result = report("llm_gpt-oss-20b", truth, pred, secs / len(texts))
    result["cost_per_1000_notes_usd"] = round(cost_per_1k, 4)
    print(f"tokens: {tin} in, {tout} out  ->  ${cost_per_1k:.4f} per 1,000 notes")
    json.dump(result, open(REPORTS / "llm_results.json", "w"), indent=2)
    print(result)