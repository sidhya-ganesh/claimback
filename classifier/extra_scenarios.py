"""Extra training scenarios for the gaps found in val mistakes.
Uses different products and wording from val so val stays an honest test."""
import json, random

random.seed(7)

SCENARIOS = {
    "missing_contents": [
        "sent {n} {item}, buyer only got {m}",
        "buyer says the box had {m} {item} in it, order was for {n}",
        "box showed up with nothing but packing paper inside",
        "customer opened it and only found the receipt and tissue paper",
        "the pack of {n} {item} came with {m} in it",
        "box was sealed but the {item} weren't in it",
    ],
    "perishable_spoiled": [
        "the {plant} arrived frozen and wilted",
        "{plant} got too cold in transit, leaves turned brown and limp",
        "the {live} were all dead when the box was opened",
        "live {live} didn't survive shipping",
        "{plant} showed up with frostbite, it's not going to make it",
        "buyer says the {live} arrived dead and the box smelled",
    ],
    "not_a_claim": [
        "ice pack was warm when it got there but the {food} was totally fine",
        "{food} came a day late but still cold, customer was happy",
        "thought the {item} were missing but buyer found them under the foam",
        "buyer messaged again, the {item} were tucked in the side of the box",
        "outside of the box was scuffed, {item} inside are perfect",
        "took longer than expected but everything arrived in great shape",
        "box got wet on the porch but the {item} inside were dry and fine",
    ],
    "lost": [
        "package 2 of {n} never showed up, the others came",
        "split the order into two boxes and only one ever arrived",
        "opened a help request with the carrier, no luck finding it after {w} weeks",
        "carrier search found nothing, package is just gone",
        "tracking hasn't moved in {w} weeks, stuck at the sorting center",
        "no scans at all since it left my post office {w} weeks ago",
    ],
    "damaged": [
        "the {item} arrived bent and won't close properly",
        "{item} came warped from the heat and doesn't work",
        "it came {d} days late and the {item} was cracked too",
        "{item} shattered inside the box",
    ],
}

FILL = {
    "item": ["stickers", "candles", "socks", "hair clips", "coasters", "keychains", "earrings", "screws"],
    "plant": ["fiddle leaf fig", "orchid", "basil seedling", "peace lily", "snake plant"],
    "live": ["crickets", "ladybugs", "mealworms", "fish", "snails"],
    "food": ["steaks", "cookie dough", "chocolate", "ice cream cake", "cheese box"],
}
OPENERS = ["", "hi, ", "update: ", "fyi ", "ord #{o}: ", "customer msg: ", "ugh. "]
CLOSERS = ["", " pls advise", " what do i do", " thx", " 😩", " let me know"]


def typo(s):
    if len(s) > 12 and random.random() < 0.3:
        i = random.randrange(1, len(s) - 2)
        s = s[:i] + s[i + 1] + s[i] + s[i + 2:]          # swap two letters
    return s.lower() if random.random() < 0.4 else s


def make(template):
    n = random.randint(4, 12)
    text = template.format(
        n=n, m=random.randint(1, n - 2), w=random.randint(3, 6), d=random.randint(2, 6),
        item=random.choice(FILL["item"]), plant=random.choice(FILL["plant"]),
        live=random.choice(FILL["live"]), food=random.choice(FILL["food"]))
    opener = random.choice(OPENERS).format(o=random.randint(10000, 99999))
    return typo(opener + text + random.choice(CLOSERS))


rows, seen = [], set()
for label, templates in SCENARIOS.items():
    for t in templates:
        for _ in range(6):                                 # 6 variants per scenario
            text = make(t)
            if text not in seen:
                seen.add(text)
                rows.append({"text": text, "label": label})

with open("data/notes_train_extra.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
print(f"wrote {len(rows)} extra training notes")