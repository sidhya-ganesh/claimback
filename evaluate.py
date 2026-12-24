# This file measures two things:
# Retrieval: for the 14 answerable questions, did the right section show up in the top 3 chunks?
# Answers: did the answer cite the right section? For the 5 uncovered ones, did it say "I couldn't find that"?

import re
from rag import retrieve, answer, FALLBACK
from eval_questions import EVAL

def has_section(text, section):
    # true if a line starts with this section, e.g. "1.5 " or "1.5.1 "
    return re.search(rf'(?m)^{re.escape(section)}(\.\d+)* [A-Z]', text) is not None

retrieval_hits, answer_hits = 0, 0
answerable = [e for e in EVAL if e["section"]]

for e in EVAL:
    reply = answer(e["q"])

    if e["section"]:
        secs = e["section"] if isinstance(e["section"], list) else [e["section"]]
        results = retrieve(e["q"])
        r_ok = any(has_section(r["text"], s) for r in results for s in secs)
        must = e.get("must_include", [])
        a_ok = (any(f"[{s}" in reply for s in secs)
                and all(w.lower() in reply.lower() for w in must))
        if r_ok:
            retrieval_hits += 1
    else:
        r_ok = None
        a_ok = reply.strip() == FALLBACK

    if a_ok:
        answer_hits += 1

    r_mark = "—" if r_ok is None else ("✅" if r_ok else "❌")
    a_mark = "✅" if a_ok else "❌"
    print(f"R:{r_mark} A:{a_mark}  {e['q']}")
    print(f"   {reply[:200]!r}\n")

print(f"Retrieval: {retrieval_hits}/{len(answerable)}")
print(f"Answers:   {answer_hits}/{len(EVAL)}")