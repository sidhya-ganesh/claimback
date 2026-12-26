"""Tests for the classifier dataset scripts. Groq is always mocked."""
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from classifier import generate_notes as notes_module
from classifier import generate_test_notes as gen
from classifier.check_data import MAX_SIMILARITY, drop_overlaps, normalize, similarity
from classifier.generate_notes import LABELS, SCENARIOS, build_notes


def note(text, label="lost"):
    return {"text": text, "label": label}


def reply(text):
    choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=text))
    return SimpleNamespace(headers={}, parse=lambda: SimpleNamespace(choices=[choice]))


@pytest.fixture
def groq(tmp_path, monkeypatch):
    """A fake client. Set groq.create.side_effect to a list of replies or errors."""
    monkeypatch.setattr(gen, "RAW_FILE", str(tmp_path / "raw.json"))
    monkeypatch.setattr(gen, "MAX_CALLS", 10)
    monkeypatch.setattr(gen.time, "sleep", lambda seconds: None)
    client = MagicMock()
    client.with_options.return_value = client
    client.create = client.chat.completions.with_raw_response.create
    return client


# --- train and val ---

def test_same_notes_every_run():
    assert build_notes() == build_notes()


def test_balanced_and_split_85_15():
    train, val = build_notes()
    assert Counter(n["label"] for n in train) == {label: 102 for label in LABELS}
    assert Counter(n["label"] for n in val) == {label: 18 for label in LABELS}


def test_no_duplicate_notes():
    train, val = build_notes()
    texts = [n["text"].lower() for n in train + val]
    assert len(texts) == len(set(texts))


def test_no_val_note_nearly_matches_a_train_note():
    train, val = build_notes()
    _, dropped = drop_overlaps(val, train)
    assert [d for d in dropped if d["matches"] in {n["text"] for n in train}] == []


def test_all_slots_filled():
    train, val = build_notes()
    assert not [n for n in train + val if "{" in n["text"] or "}" in n["text"]]


@pytest.mark.parametrize("text, label", [
    ("Tracking says delivered but customer never got it", "lost"),
    ("Box arrived but the {small} weren't inside", "missing_contents"),
    ("Arrived 3 days late but everything's fine", "not_a_claim"),
    ("Cookies showed up melted", "perishable_spoiled"),
    ("Box crushed but item is fine", "not_a_claim"),
    ("{plant} arrived dead and the pot was cracked", "perishable_spoiled"),
])
def test_hard_cases_have_the_right_label(text, label):
    assert [name for name in LABELS for s in SCENARIOS[name] if text in s["s"] + s["c"]] == [label]


def test_every_wording_is_used_and_hard_cases_are_in_train(monkeypatch):
    monkeypatch.setattr(notes_module, "make_messy", lambda text: text)
    train, val = build_notes()
    in_train, everything = [" ".join(n["text"].lower() for n in notes) for notes in (train, train + val)]
    for scenario in (s for label in LABELS for s in SCENARIOS[label]):
        for wording in scenario["s"] + scenario["c"]:
            longest = max(re.split(r"\{\w+\}", wording), key=len).lower()
            assert longest in (in_train if scenario.get("hard") else everything)


# --- overlap check ---

def test_drops_exact_match_ignoring_case_and_punctuation():
    kept, dropped = drop_overlaps([note("Item arrived CRACKED!!")], [note("item arrived cracked")])
    assert kept == [] and len(dropped) == 1


def test_drops_near_match_but_keeps_different_note():
    different = note("The candle never showed up at my door")
    kept, _ = drop_overlaps([note("The mug handle snaped off in transit"), different],
                            [note("The mug handle snapped off in transit")])
    assert kept == [different]


def test_drops_repeats_within_the_test_set():
    first = note("Never got my candle, very upset")
    kept, _ = drop_overlaps([first, note("never got my candle very upset")], [])
    assert kept == [first]


def test_similarity_threshold():
    assert similarity(normalize("box arrived empty"), normalize("Box arrived empty.")) >= MAX_SIMILARITY
    assert similarity("box arrived empty", "the cookies melted") < MAX_SIMILARITY


# --- Groq test notes ---

def test_two_calls_per_label_and_reruns_make_none(groq):
    groq.create.return_value = reply("a note")
    gen.fetch_replies(groq, "model", gen.load_raw())
    assert groq.create.call_count == 10
    gen.fetch_replies(groq, "model", gen.load_raw())
    assert groq.create.call_count == 10
    groq.with_options.assert_called_with(max_retries=0)
    assert all(call.kwargs["temperature"] == 0 for call in groq.create.call_args_list)


def test_failed_calls_count_toward_the_limit(groq):
    groq.create.side_effect = [RuntimeError("rate limited")] + [reply("a note")] * 20
    gen.fetch_replies(groq, "model", gen.load_raw())
    raw = gen.fetch_replies(groq, "model", gen.load_raw())
    assert groq.create.call_count == 10
    assert gen.reply_keys()[0] not in raw["replies"]


def test_rate_limit_stops_without_wasting_calls(groq):
    groq.create.side_effect = gen.RateLimitError("limit", response=MagicMock(), body=None)
    raw = gen.fetch_replies(groq, "model", gen.load_raw())
    assert groq.create.call_count == raw["calls"] == 1


@pytest.mark.parametrize("headers, seconds", [
    ({"x-ratelimit-remaining-tokens": "7900", "x-ratelimit-reset-tokens": "1s"}, 0),
    ({"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "29.5s"}, 30.5),
    ({"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "1m2s"}, 63),
    ({"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "500ms"}, 1.5),
])
def test_waits_only_when_tokens_run_low(headers, seconds):
    assert gen.seconds_to_wait(headers) == seconds


def test_rejected_notes_are_dropped_with_a_reason_and_never_relabeled():
    notes = [note("lid not there", "damaged"), note("lid not there", "missing_contents")]
    kept, dropped = gen.drop_rejected(notes, [{**notes[0], "reason": "missing part"}])
    assert kept == [notes[1]]
    assert dropped == [{**notes[0], "reason": "missing part"}]


def test_parse_notes_strips_numbering_bullets_and_quotes():
    text = '1. first note\n- second note\n\n"third note"\n"fourth" - from the buyer\n3 mugs broke'
    assert gen.parse_notes(text) == ["first note", "second note", "third note", '"fourth" - from the buyer', "3 mugs broke"]


def test_test_set_drops_overlaps_and_trims(monkeypatch):
    monkeypatch.setattr(gen, "PER_LABEL", 2)
    replies = {"lost/seller": "never came at all\nmissing since June\nstill waiting on my scarf, two months\nTOTALLY GONE"}
    test, dropped, _ = gen.build_test_set(replies, [note("totally gone")])
    assert len(test) == 2 and len(dropped) == 1
    assert "TOTALLY GONE" not in [n["text"] for n in test]


def test_prompts_contain_no_template_text():
    prompts = " ".join(gen.build_prompt(*key.split("/")) for key in gen.reply_keys())
    wordings = [w for label in LABELS for s in SCENARIOS[label] for w in s["s"] + s["c"]]
    assert not [w for w in wordings if normalize(w) in normalize(prompts)]
