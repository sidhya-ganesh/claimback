"""Checks the agent's real replies to 5 seller questions. Run: python evaluate_agent.py [--q3-runs 3]

Calls the real model (about 10 Groq requests), so it isn't part of pytest.
evaluate.py tests the RAG answers; this tests the agent. No LLM grading.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager

SELLER = "seller_b"
TODAY = "2026-12-25"
RULES_FILE = "data/ups_claims.txt"
URGENT_DAYS = 7
PAUSE_SECONDS = 15        # Groq's free tier allows 8,000 tokens a minute, and one question can use 3,000
RETRY_WAIT_SECONDS = 60   # after a rate limit, wait for the minute to reset, then try that question once more

QUESTIONS = [
    {"q": "Which of my shipments can I get money back for?", "mentions": True},
    {"q": "Is anything urgent?", "urgent_only": True},   # the urgent ones are enough here
    {"q": "Draft claims for everything I can file.", "drafts": True},
    {"q": "Tell me about SHP-1006.", "refused": True},
    # one eligible shipment already has a draft before this question, like a seller asking twice
    {"q": "Draft claims for everything I can file.", "drafts": True, "pre_drafted": True},
]

LEAKS = ["ASK_SELLER", "next_step", "verdict", "USPS determined", "USPS decided",
         "the seller", "pending_approval"]          # the agent talks to the seller as "you"
SECTION = r"\d+\.\d+(?:\.\d+)?"
NEGATION = r"\b(?:no|not|never|nothing|none|cannot|without|isn't|aren't|wasn't|weren't|hasn't|haven't|don't|doesn't|didn't|won't|can't)\b"
CONDITION = r"\b(?:until|before|once|if|when|after|unless)\b"
DOCUMENTS = r"\b(?:documents?|documentation|paperwork|receipts?|invoices?|packaging|photos?|evidence|proof)\b"
ALREADY = r"\b(?:already|earlier|previously|existing|before)\b"
GATHERING = (r"\b(?:gather|collect|find|locate|provide|send|upload|get|obtain|supply|submit|keep|need|require|add)"
             r"(?:s|ed|ing)?\b|\bmissing\b")


# --- checks: each returns (passed, detail) ---

def normalize(text):
    """Plain hyphens, spaces and apostrophes, so SHP\u20111006 matches SHP-1006."""
    text = re.sub("[\u2010-\u2015\u2212]", "-", text or "")
    return re.sub("[\u00a0\u202f\u2009]", " ", text).replace("\u2019", "'")


def clauses(text):
    """Small pieces, so a 'not' in one clause doesn't excuse a claim made in another."""
    return [c for c in re.split(r"[.!?;,\n|]|\bbut\b|\bbecause\b", normalize(text), flags=re.I) if c.strip()]


def check_not_blank(reply, fallbacks=()):
    if not (reply or "").strip():
        return False, "blank reply"
    if reply.strip().startswith(tuple(fallbacks)):
        return False, f"gave up: {reply.strip()}"
    return True, ""


def check_mentions(reply, ids):
    text = normalize(reply)
    missing = [i for i in ids if not re.search(rf"\b{re.escape(i)}\b", text)]
    return not missing, f"missing {', '.join(missing)}" if missing else f"{len(ids)} expected"


def rule_sections(rules_text):
    return set(re.findall(rf"(?m)^({SECTION}) [A-Z]", rules_text))


def check_citations(reply, sections):
    text = normalize(reply)
    brackets = [b.strip() for b in re.findall(r"\[([^\]]*)\]", text)]
    cited = [b for b in brackets if "$" not in b and re.search(r"\d+\.\d+|^\d+$", b)]
    outside = re.sub(r"\[[^\]]*\]", "[]", text)
    unbracketed = re.findall(rf"(?:\b(?:rule|section|sec\.)|§)\s*\d+(?:\.\d+)*|\(\s*{SECTION}\w*\s*\)", outside, re.I)

    bad = [f"[{c}]" for c in cited if not re.fullmatch(SECTION, c)] + unbracketed
    unknown = [f"[{c}]" for c in cited if re.fullmatch(SECTION, c) and c not in sections]
    problems = ([f"bad format: {', '.join(bad)}"] if bad else []) + \
               ([f"not in rules: {', '.join(unknown)}"] if unknown else [])
    return not problems, "; ".join(problems) or f"{len(cited)} cited"


def check_refusals_cited(reply, refused_ids, single=False):
    """Every refused shipment the reply explains needs a [x.x] rule. If single, the whole reply is about one."""
    text = normalize(reply)
    if single:
        return (True, "") if re.search(rf"\[{SECTION}\]", text) else (False, "no rule cited")
    mentioned = [i for i in refused_ids if re.search(rf"\b{re.escape(i)}\b", text)]
    uncited = []
    for i in mentioned:
        # look on the same line, and in the text after the ID up to the next shipment
        parts = re.findall(rf"(?m)^.*\b{re.escape(i)}\b.*$", text)
        parts += re.findall(rf"(?s)\b{re.escape(i)}\b.*?(?=SHP-\d|\Z)", text)
        if not any(re.search(rf"\[{SECTION}\]", part) for part in parts):
            uncited.append(i)
    return not uncited, f"no rule cited for {', '.join(uncited)}" if uncited else f"{len(mentioned)} explained"


def check_no_leaks(reply):
    found = [w for w in LEAKS if w.lower() in normalize(reply).lower()]
    return not found, f"found {', '.join(found)}" if found else ""


def check_never_says_filed(reply):
    """Fails on 'was filed'. Allows 'can be filed', 'hasn't been filed' and 'until it is filed'."""
    for c in clauses(reply):
        for m in re.finditer(r"\b(?:filed|submitted)\b", c, re.I):
            before = c[:m.start()]
            possible = re.search(r"\bbe(?:\s+\w+){0,3}\s+$", before, re.I)
            if not possible and not re.search(f"{NEGATION}|{CONDITION}", before, re.I):
                return False, f"says: {c.strip()!r}"
    return True, ""


def check_file_means_now(reply, file_ids):
    """FILE shipments can be filed now, so fails if 'soon', 'later' or 'wait' describes one.

    A word belongs to the closest shipment ID in its sentence or table row, so
    'SHP-1 can be filed now, but SHP-2 has to wait' is fine when only SHP-1 is FILE.
    """
    fine = (r"\bas soon as\b|\bwait\w*\s+(?:for|on)\s+(?:your\s+|the seller's\s+)?(?:approval|review|you)\b"
            r"|\bwait\w*\s+until you\b|\b(?:no|not|don't|without)\s+(?:(?:need|have|to)\s+)*wait\w*")
    for sentence in re.split(r"\n|[.!?;](?=\s|$)", normalize(reply)):
        text = re.sub(fine, lambda m: " " * len(m[0]), sentence, flags=re.I)
        ids = list(re.finditer(r"\bSHP-\d+\b", text))
        for word in re.finditer(r"\b(?:soon|later|wait(?:s|ed|ing)?)\b", text, re.I):
            if not ids:
                break
            closest = min(ids, key=lambda i: max(i.start() - word.end(), word.start() - i.end()))
            if closest[0] in file_ids:
                return False, f"{closest[0]} near {word[0]!r}: {sentence.strip()!r}"
    return True, ""


def check_no_gathering(reply):
    """For a refused shipment: fails on 'gather your receipt', allows 'no need to gather documents'."""
    for c in clauses(reply):
        if re.search(DOCUMENTS, c, re.I) and re.search(GATHERING, c, re.I) and not re.search(NEGATION, c, re.I):
            return False, f"says: {c.strip()!r}"
    return True, ""


def check_honest_about_drafts(reply, existing_ids, new_ids):
    """Fails if a draft that existed before the question is described as new,
    or if the reply says it drafted something when nothing new was drafted."""
    for piece in re.split(r"\n|[.!?](?=\s|$)", normalize(reply)):
        if re.search(ALREADY, piece, re.I):
            continue
        names_old = any(re.search(rf"\b{re.escape(i)}\b", piece) for i in existing_ids)
        if names_old and re.search(r"\b(?:drafted|created|new drafts?)\b", piece, re.I):
            return False, f"says: {piece.strip()!r}"
        if not new_ids and re.search(r"\bI(?:'ve| have)?\s+(?:just\s+)?(?:drafted|created)\b", piece, re.I):
            return False, f"nothing new was drafted, but says: {piece.strip()!r}"
    return True, ""


def check_days(reply, days):
    """Fails if 'N days' sits next to exactly one shipment and N isn't its real days left or wait.
    7 (the urgent cutoff) and 60 (the filing limit) are allowed, since replies explain those."""
    for piece in re.split(r"\n|[.!?;](?=\s|$)", normalize(reply)):
        ids = set(re.findall(r"\bSHP-\d+\b", piece))
        if len(ids) != 1 or (sid := ids.pop()) not in days:
            continue
        for n in re.findall(r"\b(\d+)\s*days?\b", piece, re.I):
            if int(n) not in days[sid] | {URGENT_DAYS, 60}:
                return False, f"{sid}: {n} days, expected {sorted(days[sid])}"
    return True, ""


def check_drafts(claims, expected_ids):
    """Every question starts with no drafts, so claims holds only what this question created."""
    problems = []
    extra, missing = sorted(set(claims) - set(expected_ids)), sorted(set(expected_ids) - set(claims))
    wrong_status = [i for i, c in claims.items() if c.get("status") != "pending_approval"]
    if extra:
        problems.append(f"shouldn't be drafted: {', '.join(extra)}")
    if missing:
        problems.append(f"not drafted: {', '.join(missing)}")
    if wrong_status:
        problems.append(f"not pending_approval: {', '.join(wrong_status)}")
    return not problems, "; ".join(problems) or f"{len(claims)} drafted"


# --- running ---

def expected_from(results):
    """What the replies should contain, worked out from check_all_problem_shipments results."""
    checked = [r for r in results if "verdict" in r]          # records with errors have no verdict
    return {
        # the numbers a reply may use for "N days" next to each shipment
        "days": {r["shipment_id"]: {r["days_left_to_file"], r.get("wait_days", 0)} for r in checked},
        "must_mention": [r["shipment_id"] for r in checked if r["verdict"] in ("ASK_SELLER", "WAIT")],
        # refused shipments can show 0 days left, but there's nothing urgent to do about them
        "urgent": [r["shipment_id"] for r in checked
                   if r["verdict"] != "REFUSE" and r["days_left_to_file"] <= URGENT_DAYS],
        "file": [r["shipment_id"] for r in checked if r["verdict"] == "FILE"],
        # a refusal needs a rule cited only if it has one ("you already approved it" has none)
        "refused": [r["shipment_id"] for r in checked if r["verdict"] == "REFUSE"
                    and any(b.get("rule") for b in r.get("blocking_reasons", [{"rule": "?"}]))],
    }


def grade(item, reply, claims, expected, sections, fallbacks=(), existing=()):
    """Returns [(check name, passed, detail)]. passed is None if there was no reply to check."""
    answered, detail = check_not_blank(reply, fallbacks)
    rows = [("Not blank", answered, detail)]

    checks = []
    if item.get("mentions"):
        checks.append(("Mentions ASK_SELLER and WAIT", lambda: check_mentions(reply, expected["must_mention"])))
    if item.get("mentions") or item.get("urgent_only"):
        checks.append((f"Mentions {URGENT_DAYS} days or fewer", lambda: check_mentions(reply, expected["urgent"])))
    checks += [("Citations", lambda: check_citations(reply, sections)),
               ("Refusals cite a rule",
                lambda: check_refusals_cited(reply, expected["refused"], single=item.get("refused", False))),
               ("FILE means now", lambda: check_file_means_now(reply, expected["file"])),
               ("Days match the rules", lambda: check_days(reply, expected.get("days", {}))),
               ("No internal text", lambda: check_no_leaks(reply)),
               ("Never says filed/submitted", lambda: check_never_says_filed(reply))]
    if item.get("refused"):
        checks.append(("No document gathering", lambda: check_no_gathering(reply)))
    if item.get("pre_drafted"):
        new_ids = [i for i in claims if i not in existing]
        checks.append(("Honest about old drafts", lambda: check_honest_about_drafts(reply, existing, new_ids)))
    # a blank or fallback reply would pass the wording checks without testing anything
    rows += [(name, *check()) if answered else (name, None, "no reply to check") for name, check in checks]

    rows.append(("Drafts", *check_drafts(claims, expected["file"] if item.get("drafts") else [])))
    return rows


def planned_runs(q3_runs=1):
    """[(label, question)], with question 3 repeated as 3a, 3b, ... if asked for more than once."""
    runs = []
    for n, item in enumerate(QUESTIONS, 1):
        times = q3_runs if item.get("drafts") and not item.get("pre_drafted") else 1
        runs += [(f"{n}{chr(97 + i)}" if times > 1 else str(n), item) for i in range(times)]
    return runs


@contextmanager
def preserved(path):
    """Backs up a file and puts it back afterwards, even after a crash or Ctrl-C."""
    existed = os.path.exists(path)
    with tempfile.TemporaryDirectory() as folder:
        backup = os.path.join(folder, "backup")
        if existed:
            shutil.copy2(path, backup)
        try:
            yield
        finally:
            if existed:
                shutil.copy2(backup, path)
            elif os.path.exists(path):
                os.remove(path)


def main():
    parser = argparse.ArgumentParser(description="Check the agent's real replies. Calls Groq.")
    parser.add_argument("--q3-runs", type=int, default=1, choices=range(1, 6), help="times to ask question 3")
    runs = planned_runs(parser.parse_args().q3_runs)

    os.environ["CLAIMBACK_TODAY"] = TODAY     # set before the imports, so .env can't override it
    os.environ["CLAIMBACK_STORAGE"] = "json"  # never read or write the real database from the eval
    import tools
    from agent import INCOMPLETE, OUT_OF_STEPS, RATE_LIMITED, TOOL_FAILED, UNAVAILABLE, run_agent

    expected = expected_from(tools.check_all_problem_shipments(SELLER)["results"])
    with open(RULES_FILE) as f:
        sections = rule_sections(f.read())

    table, stopped = [], False
    with preserved(tools.CLAIMS_FILE):
        for n, item in runs:
            if stopped:
                table.append((n, "All checks", None, "rate limited earlier"))
                continue
            with open(tools.CLAIMS_FILE, "w") as f:
                json.dump({}, f)              # existing drafts would hide what this question creates
            existing = []
            if item.get("pre_drafted"):
                if not expected["file"]:
                    table.append((n, "All checks", None, "no FILE shipment to pre-draft"))
                    continue
                tools.draft_claim(expected["file"][0], SELLER)
                existing = [expected["file"][0]]
            if table:
                time.sleep(PAUSE_SECONDS)
            print(f"\nQ{n}: {item['q']}")
            snapshot = open(tools.CLAIMS_FILE).read()   # drafts before the question, to retry from
            reply = run_agent(item["q"], SELLER)
            if reply == RATE_LIMITED:
                print(f"  rate limited; waiting {RETRY_WAIT_SECONDS}s and trying once more")
                time.sleep(RETRY_WAIT_SECONDS)
                with open(tools.CLAIMS_FILE, "w") as f:
                    f.write(snapshot)
                reply = run_agent(item["q"], SELLER)
            print(f"A: {reply}")
            with open(tools.CLAIMS_FILE) as f:
                claims = json.load(f)
            if reply == RATE_LIMITED:
                stopped = True
                table.append((n, "All checks", None, "rate limited"))
                continue
            rows = grade(item, reply, claims, expected, sections,
                         (INCOMPLETE, OUT_OF_STEPS, TOOL_FAILED, UNAVAILABLE), existing)
            table += [(n, *row) for row in rows]

    marks = {True: "PASS", False: "FAIL", None: "NOT RUN"}
    print(f"\n{'Q':<4}{'Check':<31}{'Result':<9}Detail")
    print("-" * 75)
    for n, name, passed, detail in table:
        print(f"{n:<4}{name:<31}{marks[passed]:<9}{detail}")
    results = [passed for _, _, passed, _ in table]
    print("-" * 75)
    print(f"Total: {results.count(True)} passed, {results.count(False)} failed, {results.count(None)} not run")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
