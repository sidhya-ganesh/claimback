"""Writes the test set with the Groq model, not the templates. Never train or tune on it.

Run: python -m classifier.generate_test_notes
Makes two calls per label (one per persona), at most MAX_CALLS in total, failures included. Raw replies are saved to
data/notes_test_raw.json, so running it again reuses them. Delete that file to generate a new set.
Notes that failed review are listed with a reason in data/notes_test_rejected.jsonl and left out.
"""
import json
import os
import random
import re
import time

from groq import RateLimitError

from classifier.check_data import TEST_FILE, drop_overlaps, load_notes, print_dropped
from classifier.generate_notes import LABELS, TRAIN_FILE, VAL_FILE, save_notes

RAW_FILE = "data/notes_test_raw.json"
REJECTED_FILE = "data/notes_test_rejected.jsonl"
MAX_CALLS = 12               # 10 replies, plus 2 calls lost to Groq's daily limit
PER_LABEL = 20
MAX_TOKENS = 4096
TOKENS_PER_CALL = 6000       # prompt plus reply; wait if Groq says fewer are left this minute

RULES = """- lost: the package never reached the buyer. Marked delivered but never received, or no scans or progress for WEEKS. Food and plants that never came are also lost.
- damaged: the product itself is broken or ruined. Small cosmetic wear (a scratch, a dent, a torn cover) counts as damaged.
- missing_contents: the package arrived but something packed in it is not there. Any missing part counts, even a small one, unless the main item is also broken. If the main item is broken, it is damaged.
- perishable_spoiled: food, flowers, plants or live goods arrived spoiled, melted, rotten or dead. This wins even if the packaging or pot also broke.
- not_a_claim: nothing the carrier owes money for. A delay of a few days, or no recent scans for a few days, is not_a_claim unless it has been weeks. Also: only the outer box is ugly and the product is fine, the package turned up, still on its way, a seller mistake, a return or change of mind, a question, praise."""

# label -> (what to spread the notes over, words to avoid, products)
BRIEFS = {
    "lost": ("scan says delivered but the buyer has nothing; no scans for several weeks; left with a stranger and "
             "unrecoverable; carrier search failed; one parcel of two never came. Always make clear that it has been "
             "weeks, or that it was scanned as delivered and never received",
             "lost, missing",
             "yoga mat, baby blanket, headphones, cookbook, leather belt, puzzle, dog collar, desk lamp, jam jars, "
             "running shoes, bracelet, sewing kit, coffee beans, wall clock"),
    "damaged": ("snapped, bent, shattered, stained by water, dented, scratched, ripped, won't switch on, leaking "
                "container that ruined a non-food product. Say what is wrong with the product, not just the box",
                "damaged, damage, broken",
                "guitar pedal, ceramic lamp, paperback, sunglasses, wooden stool, wall mirror, model train, watercolor, "
                "leather journal, perfume, bike helmet, clock radio, tea set, laptop stand"),
    "missing_contents": ("empty package; one of several products not there; a part or accessory not there; fewer pieces "
                         "than ordered; opened and taken from. The package always arrived, and the main item is never broken",
                         "missing, lost",
                         "chess set, camera bag, lipstick trio, desk with screws, doll clothes, tea sampler, ring, "
                         "drone with remote, sock bundle, paint set, watch with spare strap, LEGO kit, sheet music, tent"),
    "perishable_spoiled": ("mold, melting, bad smell, thawed, wilted, frozen to death, live goods dead on arrival, gone "
                           "off after a delay. It always arrived, and it is always unusable",
                           "spoiled, perishable",
                           "macarons, tulips, frozen dumplings, strawberries, gouda, bonsai, live shrimp, butter, "
                           "cupcakes, basil plant, smoked trout, tomatoes, fresh pasta, gummy candy"),
    "not_a_claim": ("a few days late and fine; no scan for two or three days; outer box crushed and product perfect; "
                    "turned up at a neighbor's; seller sent the wrong size; buyer wants to return; asking when it ships; "
                    "happy review. Never describe a flaw in the product or an absent part",
                    "claim",
                    "raincoat, blender, honey, silver ring, tent, backpack, cactus, pajamas, coffee grinder, fishing rod, "
                    "brownies, throw blanket, earbuds, planner"),
}

# persona -> (who is writing, one format per note)
PERSONAS = {
    "seller": ("a stressed person who runs a small online shop alone and jots notes on their own shipment records",
               ["3 to 6 words, all lowercase, no punctuation",
                "4 to 9 words, with abbreviations like pkg, cust, rcvd, w/",
                "one sentence with two realistic typos",
                "one neat sentence that includes an order number",
                "a long rant of 5 to 7 sentences with run-ons, including a dollar amount",
                "a long, exhausted late-night rant of 4 to 6 sentences with one emoji",
                "two sentences that mention a price and a mailing date",
                "a lowercase question to themselves about what to do",
                "TRICKY: 2 or 3 sentences that also touch on another category, but the rules still give this one",
                "TRICKY: one short sentence that also touches on another category, but the rules still give this one",
                "3 to 7 words plus an emoji",
                "a calm, factual log entry of 3 sentences",
                "two lowercase sentences with abbreviations and a typo",
                "two angry sentences about the post office with a few words in CAPS"]),
    "customer": ("buyers whose complaints or messages were pasted into the record by the seller",
                 ["a formal email with a greeting and a sign-off name",
                  "a furious message, partly in CAPS",
                  "a lowercase text message of 4 to 8 words",
                  "a long, rambling message of 5 to 7 sentences with a personal story",
                  "two polite sentences with an order number",
                  "a message typed on a phone with several typos and no punctuation",
                  "3 to 6 words",
                  "one casual sentence with two emojis",
                  "a forwarded email that starts with 'Fwd:' and a subject, then 2 or 3 sentences",
                  "a second follow-up that mentions the dollar amount they paid",
                  "TRICKY: 2 or 3 sentences that also touch on another category, but the rules still give this one",
                  "TRICKY: one sentence that also touches on another category, but the rules still give this one",
                  "4 sentences about a gift for someone",
                  "a slangy message with abbreviations like u, idk, omg"]),
}

PROMPT = """You write realistic notes found on USPS shipment records of small online sellers. The writer is {persona}.

Every note must be labeled {label} under these rules:
{rules}

Write {n} notes, all clearly {label}. Spread them over different situations: {situations}.
Use a different product in each note, for example: {products}.
Say what happened in plain words so the label is certain from the note alone, but avoid these words: {avoid}.
Every note must have its own wording and sentence structure. Don't reuse an opening or a phrase.

Note formats, in order:
{formats}

Output exactly {n} numbered lines, "1. " to "{n}. ", one note per line. Keep long notes and emails on a single line.
Output only the note text after the number, with no format names, labels or explanations."""


def build_prompt(label, persona):
    who, formats = PERSONAS[persona]
    situations, avoid, products = BRIEFS[label]
    return PROMPT.format(persona=who, label=label, rules=RULES, n=len(formats), situations=situations,
                         products=products, avoid=avoid,
                         formats="\n".join(f"{i}. {f}" for i, f in enumerate(formats, 1)))


def seconds_to_wait(headers):
    """How long until Groq's per-minute token limit has room for another call. 0 if it already does."""
    if int(headers.get("x-ratelimit-remaining-tokens", TOKENS_PER_CALL)) >= TOKENS_PER_CALL:
        return 0
    units = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}
    parts = re.findall(r"([\d.]+)(ms|s|m|h)", headers.get("x-ratelimit-reset-tokens", "60s"))
    return min(sum(float(n) * units[unit] for n, unit in parts) + 1, 65)


def load_raw():
    if not os.path.exists(RAW_FILE):
        return {"calls": 0, "replies": {}}
    with open(RAW_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_raw(raw):
    with open(RAW_FILE, "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=2, ensure_ascii=False)


def reply_keys():
    return [f"{label}/{persona}" for label in LABELS for persona in PERSONAS]


def fetch_replies(client, model, raw):
    """Asks once for each label and persona with no saved reply. Failed calls count toward MAX_CALLS too."""
    client = client.with_options(max_retries=0)    # the client's own retries would go past MAX_CALLS
    wait = 0
    for key in reply_keys():
        if key in raw["replies"]:
            continue
        if raw["calls"] >= MAX_CALLS:
            print(f"  !! No calls left for {key}")
            continue
        time.sleep(wait)
        wait = 60                                  # after an error, let the per-minute limit reset
        raw["calls"] += 1
        save_raw(raw)                              # count it before calling, in case of a crash
        try:
            raw_response = client.chat.completions.with_raw_response.create(
                model=model, messages=[{"role": "user", "content": build_prompt(*key.split("/"))}],
                temperature=0, reasoning_effort="low", max_completion_tokens=MAX_TOKENS)
            response = raw_response.parse()
        except Exception as e:
            print(f"  !! {key} failed: {type(e).__name__}: {e}")
            if isinstance(e, RateLimitError):      # the next call would fail too, so don't waste it
                break
            continue
        wait = seconds_to_wait(raw_response.headers)
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            print(f"  !! {key} stopped early: {choice.finish_reason}")
        if (choice.message.content or "").strip():
            raw["replies"][key] = choice.message.content
            save_raw(raw)
    return raw


def parse_notes(reply):
    """One note per line, without any numbering, bullets or quotes around the whole line."""
    notes = []
    for line in reply.splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]\s+|[-*•]\s+)", "", line).strip()
        if len(line) > 1 and line[0] in "\"“" and line[-1] in "\"”" and not re.search("[\"“”]", line[1:-1]):
            line = line[1:-1].strip()
        if line:
            notes.append(line)
    return notes


def drop_rejected(notes, rejected):
    """Returns (kept, dropped). Drops notes that failed review; labels are never changed."""
    reasons = {(r["label"], r["text"]): r["reason"] for r in rejected}
    kept = [n for n in notes if (n["label"], n["text"]) not in reasons]
    dropped = [{**n, "reason": reasons[n["label"], n["text"]]} for n in notes if (n["label"], n["text"]) in reasons]
    return kept, dropped


def build_test_set(replies, reference, rejected=()):
    """Returns (notes, overlaps, failed_review) with at most PER_LABEL notes per label."""
    candidates = [{"text": text, "label": key.split("/")[0]}
                  for key in reply_keys() for text in parse_notes(replies.get(key, ""))]
    reviewed, failed_review = drop_rejected(candidates, rejected)
    kept, overlaps = drop_overlaps(reviewed, reference)
    random.seed(42)
    test = []
    for label in LABELS:
        notes = [n for n in kept if n["label"] == label]
        if len(notes) < PER_LABEL:
            print(f"  !! Only {len(notes)} notes for {label}")
        test += random.sample(notes, min(PER_LABEL, len(notes)))
    return test, overlaps, failed_review


def main():
    reference = load_notes(TRAIN_FILE) + load_notes(VAL_FILE)
    rejected = load_notes(REJECTED_FILE) if os.path.exists(REJECTED_FILE) else []
    raw = load_raw()
    if any(key not in raw["replies"] for key in reply_keys()):
        from agent import MODEL, client            # imported here so tests and reruns don't need Groq
        raw = fetch_replies(client, MODEL, raw)
    test, overlaps, failed_review = build_test_set(raw["replies"], reference, rejected)
    print(f"Dropped {len(failed_review)} notes that failed review")
    for note in failed_review:
        print(f"  [{note['label']}] {note['text']!r}\n    reason: {note['reason']}")
    print_dropped(overlaps)
    save_notes(TEST_FILE, test)
    print(f"wrote {len(test)} test notes ({raw['calls']} Groq calls)")


if __name__ == "__main__":
    main()
