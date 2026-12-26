"""Drops test notes that match a train or val note, then prints counts and samples to skim.

Run: python -m classifier.check_data
"""
import json
import random
import re
from collections import Counter
from difflib import SequenceMatcher

from classifier.generate_notes import LABELS, TRAIN_FILE, VAL_FILE, save_notes

TEST_FILE = "data/notes_test.jsonl"
MAX_SIMILARITY = 0.85


def load_notes(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def normalize(text):
    """Lowercase words only, so case, punctuation and emojis don't hide a match."""
    text = text.lower().replace("\u2019", "").replace("'", "")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def similarity(a, b):
    """0 to 1 on normalized text. Returns 0 early when the pair can't reach MAX_SIMILARITY."""
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    if matcher.real_quick_ratio() < MAX_SIMILARITY or matcher.quick_ratio() < MAX_SIMILARITY:
        return 0.0
    return matcher.ratio()


def drop_overlaps(test, reference):
    """Returns (kept, dropped). Drops matches with reference notes and repeats within the test set."""
    others = [(normalize(n["text"]), n["text"]) for n in reference]
    kept, dropped = [], []
    for note in test:
        text = normalize(note["text"])
        match = next((original for other, original in others if similarity(text, other) >= MAX_SIMILARITY), None)
        if match is None:
            kept.append(note)
            others.append((text, note["text"]))
        else:
            dropped.append({"note": note, "matches": match})
    return kept, dropped


def print_dropped(dropped):
    print(f"Dropped {len(dropped)} overlapping test notes")
    for d in dropped:
        print(f"  [{d['note']['label']}] {d['note']['text']!r}\n    matches {d['matches']!r}")


def main():
    train, val, test = load_notes(TRAIN_FILE), load_notes(VAL_FILE), load_notes(TEST_FILE)
    test, dropped = drop_overlaps(test, train + val)
    print_dropped(dropped)
    if dropped:
        save_notes(TEST_FILE, test)

    counts = {name: Counter(n["label"] for n in notes) for name, notes in
              [("train", train), ("val", val), ("test", test)]}
    print(f"\n{'label':<20}" + "".join(f"{name:>7}" for name in counts))
    for label in LABELS:
        print(f"{label:<20}" + "".join(f"{c[label]:>7}" for c in counts.values()))
    print(f"{'total':<20}" + "".join(f"{sum(c.values()):>7}" for c in counts.values()))

    random.seed(42)
    for label in LABELS:
        notes = [n["text"] for n in test if n["label"] == label]
        print(f"\n{label}")
        for text in random.sample(notes, min(3, len(notes))):
            print(f"  - {text}")


if __name__ == "__main__":
    main()
