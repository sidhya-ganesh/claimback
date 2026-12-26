"""Writes the test set with the Groq model, not the templates. Never train or tune on it.

Run: python -m classifier.generate_test_notes
Makes one call per label, at most 5 in total. Raw replies are saved to data/notes_test_raw.json,
so running it again reuses them. Delete that file to generate a new test set.
"""
import json
import os
import random
import re
import time

from classifier.check_data import TEST_FILE, drop_overlaps, load_notes, print_dropped
from classifier.generate_notes import LABELS, TRAIN_FILE, VAL_FILE, save_notes

RAW_FILE = "data/notes_test_raw.json"
MAX_CALLS = 5
ASK_FOR = 24                 # a few spares, in case some are dropped
PER_LABEL = 20
SECONDS_BETWEEN_CALLS = 40   # stay under Groq's tokens-per-minute limit

DEFINITIONS = {
    "lost": "The package never reached the buyer and is missing: no delivery, no scans for weeks, or marked "
            "delivered when it wasn't. A food or plant package that never came is also lost.",
    "damaged": "The package reached the buyer but the product itself is physically broken or ruined. "
               "Not food or plants that spoiled or died.",
    "missing_contents": "The package reached the buyer but some or all of what was packed is not in it. "
                        "This still applies if the packaging was torn or crushed.",
    "perishable_spoiled": "Food, flowers, plants or other live or perishable goods reached the buyer spoiled, melted, "
                          "rotten or dead. This still applies if the packaging or a container also broke.",
    "not_a_claim": "Nothing the carrier owes money for: a short delay with the product fine, ugly packaging with the "
                   "product fine, a package that turned up, still on its way, seller mistakes, returns, questions, praise.",
}

PROMPT = """Write {n} different notes that a small online seller might have saved on a USPS shipment record.
Every note must clearly belong to this category:

{label}: {definition}

Make them realistic and different from each other:
- About a third in the seller's own words, a third as messages from the customer, and the rest quick jottings of a few words.
- Vary the length from 4 words to 5 sentences, and the mood from calm to furious.
- Use many different products, and don't start two notes the same way.
- Some should have typos, no capitals, slang, abbreviations or an emoji. Some should be neat.
- A few should mention a price, date or order number that doesn't matter.
- At least 6 should be tricky: they mention something that sounds like another category
  ({others}), but a careful reader would still choose {label}.
Never write the category name as a label or explain the note.

Output exactly {n} lines, one note per line, with no numbering, bullets, blank lines or surrounding quotes."""


def load_raw():
    if not os.path.exists(RAW_FILE):
        return {"calls": 0, "replies": {}}
    with open(RAW_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_raw(raw):
    with open(RAW_FILE, "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=2, ensure_ascii=False)


def fetch_replies(client, model, raw):
    """Asks once for each label that has no saved reply. Failed calls count toward MAX_CALLS too."""
    client = client.with_options(max_retries=0)    # the client's own retries would go past MAX_CALLS
    waiting = False
    for label in LABELS:
        if label in raw["replies"]:
            continue
        if raw["calls"] >= MAX_CALLS:
            print(f"  !! No calls left for {label}")
            continue
        if waiting:
            time.sleep(SECONDS_BETWEEN_CALLS)
        waiting = True
        raw["calls"] += 1
        save_raw(raw)                              # count it before calling, in case of a crash
        prompt = PROMPT.format(n=ASK_FOR, label=label, definition=DEFINITIONS[label],
                               others=", ".join(other for other in LABELS if other != label))
        try:
            response = client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": prompt}],
                temperature=0, reasoning_effort="low", max_completion_tokens=4096)
        except Exception as e:
            print(f"  !! {label} failed: {type(e).__name__}: {e}")
            continue
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            print(f"  !! {label} stopped early: {choice.finish_reason}")
        if (choice.message.content or "").strip():
            raw["replies"][label] = choice.message.content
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


def build_test_set(replies, reference):
    """Returns (notes, dropped) with at most PER_LABEL notes per label."""
    candidates = [{"text": text, "label": label} for label in LABELS for text in parse_notes(replies.get(label, ""))]
    kept, dropped = drop_overlaps(candidates, reference)
    random.seed(42)
    test = []
    for label in LABELS:
        notes = [n for n in kept if n["label"] == label]
        if len(notes) < PER_LABEL:
            print(f"  !! Only {len(notes)} notes for {label}")
        test += random.sample(notes, min(PER_LABEL, len(notes)))
    return test, dropped


def main():
    reference = load_notes(TRAIN_FILE) + load_notes(VAL_FILE)
    raw = load_raw()
    if any(label not in raw["replies"] for label in LABELS):
        from agent import MODEL, client            # imported here so tests and reruns don't need Groq
        raw = fetch_replies(client, MODEL, raw)
    test, dropped = build_test_set(raw["replies"], reference)
    print_dropped(dropped)
    save_notes(TEST_FILE, test)
    print(f"wrote {len(test)} test notes ({raw['calls']} Groq calls)")


if __name__ == "__main__":
    main()
