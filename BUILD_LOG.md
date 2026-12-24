# ClaimBack build log

ClaimBack is an AI agent that reads a seller's shipments, finds refunds carriers owe them, and drafts the claims for a person to approve. This log covers every decision I made building it, what broke, and how I fixed it.

The first piece is a RAG system: ask a question about carrier claim rules and get a grounded answer that cites the exact section.

---

## Day 1: Picking the data and first chunking

### Choosing the source
I needed real carrier claim rules. I picked the USPS Domestic Mail Manual, section 609 (Filing Indemnity Claims for Loss or Damage):
- It's a published federal regulation, so it's public.
- It's long (about 24,000 characters) with long paragraphs, numbered sections, lists, a table, and repeated page headers. Messy enough to test real chunking.

### First chunker
Plan: split on blank lines into paragraphs, pack paragraphs into chunks of up to 500 characters, and start each new chunk with the last 100 characters of the previous one (overlap) so a rule cut at a boundary still appears whole somewhere.

What broke:
- **0 chunks.** The text file was empty because I hadn't saved it yet. I added a check that prints the file's character count first.
- **1 chunk of 23,739 characters.** Text copied from a PDF has single line breaks, not blank lines, so the whole file was one "paragraph." My function for splitting long paragraphs existed but wasn't being called.

### Splitting long paragraphs
I added `split_long_paragraph`: split by sentences, combine short sentences up to 500 characters, and hard-cut any single sentence that's still too long.

What broke: my first sentence splitter split at every period, so `609.4.1` became `609. 4. 1` and `$5.00` became `$5. 00`. That would quietly corrupt rule numbers and dollar amounts. I changed it to split only when a period is followed by whitespace, and wrote a test that checks those values come out whole.

**Result:** 57 chunks, longest 602 characters (500 + a 2-character line break + 100 overlap).

---

## Day 2: Cleaning, section-based chunks, and embeddings

### Cleaning
Every PDF page repeated a 4-line header ("Domestic Mail Manual • Updated..."). Headers add noise to every chunk they land in, so I strip them before chunking. 57 → 53 chunks.

### Splitting by section instead of paragraph
Each numbered section (like `1.4 When to File`) is one rule, so sections are a better unit than paragraphs. I split right before each heading. I also made overlap start at a word boundary so chunks don't start mid-word. → 62 chunks.

### Embeddings and search
- Stored chunks in ChromaDB using its default embedding model (all-MiniLM-L6-v2).
- The question gets embedded with the same model, and the closest chunks come back.
- Used a persistent client so the database survives between runs.

Bug: `upsert` replaces chunks with the same ID but never deletes old ones. If re-chunking produces fewer chunks, stale chunks stay searchable. I now clear the collection before rebuilding.

### First retrieval test
Three questions:
- "Can I appeal a denied claim?" → found the appeal section.
- "How long do I have to file a damage claim?" → missed. The 60-day rule (section 1.4) is short, so my packing loop merged it into the same chunk as the long "Who May File" list in 1.3. The chunk's embedding was mostly about *who* can file, so a *when* question didn't match it well.
- The distance scores also looked bad (0.7–1.3). ChromaDB defaults to squared L2 distance, not cosine, so the usual "under 0.3 is good" rule didn't apply.

---

## Day 3: One rule per chunk, and generating answers

### Fixes
1. **Start a new chunk at every section heading**, even if the next section would fit. A new section starts with no overlap, since the end of the previous section is unrelated noise.
2. **Keep list letters with their items.** The sentence splitter treated "e." as the end of a sentence, cutting list items apart.
3. **Drop heading-only chunks.** The PDF's table of contents created chunks with headings and no rules.
4. **Switched to cosine distance**, which required recreating the collection.

**Result:**

| Question | Top result | Score |
|---|---|---|
| Damage claim deadline | 1.4 When to File | 0.256 |
| Proof of value | 3.2 Proof of Value | 0.367 |
| Appeal a denied claim | 6.2 Appealing a Claim Decision | 0.364 |

I shipped these as my first pull request. Afterward, I found the heading-only filter was outside its function, so it had never run. Fixed in the next PR.

### Answering questions
`answer(question)` retrieves the top 3 chunks and sends them to an LLM (Groq) with a strict prompt:
- Answer only from the provided rules.
- Cite the section number, like [1.4].
- If the answer isn't there, reply with one exact fallback sentence.

Design choices:
- **Instructions go in the system message, retrieved rules go in the user message.** Keeping instructions and data separate means text inside a document can't act like an instruction. That matters later, when the agent reads seller notes.
- **One exact fallback sentence** so code can check for it.

The model I'd used before (`llama-3.3-70b-versatile`) had been retired, so I listed the models available to my key and picked `openai/gpt-oss-120b`. I keep the model name in one constant.

Test: "Does FedEx refund late packages?" → "I couldn't find that in the USPS claim rules I have." It refused rather than making something up.

---

## Day 4: Building an eval

Three hand-picked questions weren't enough, so I built a test set.

### Test set
19 questions, each labeled with the section that answers it (checked against the source text):
- 10 direct questions
- 4 reworded questions that avoid the rule's wording ("My box arrived crushed, how long do I have?")
- 5 questions the rules don't cover (international insurance, tracking, FedEx, weather)

I first drafted questions with section numbers that didn't exist in the document. A wrong label makes the score wrong, so now every label is checked against the exact sentence.

### Two scores, not one
- **Retrieval:** did the right section show up in the top 3?
- **Answer:** did the reply cite the right section? For uncovered questions, did it return the exact fallback?

Scoring both shows *where* a failure happens. Right section found but a bad answer means a prompt problem. Section never found means a chunking or search problem.

### Results

| Change | Retrieval | Answers |
|---|---|---|
| Baseline (gpt-oss-120b) | 11/14 | 15/19 |
| temperature 0 + clean up citation brackets | 11/14 | 16/19 |
| Repeat the section heading on continuation chunks | 11/14 | 16/19 |
| Switched to gpt-oss-20b (hit the free daily limit), new baseline | 11/14 | 15/19 |
| Accept more than one correct section where fair | 11/14 | 16/19 |

What I learned from each step:
- **Scores moved between runs with no code change.** LLM output varies, so I set temperature to 0. Now a score only changes when my code does.
- **The model sometimes cited with 【】 instead of [].** I clean that up in code instead of trusting the prompt.
- **Section 3.2 (Proof of Value) was split across 3 chunks, and only the first had the heading.** The other two never said "proof of value," so they didn't match the question. I made every continuation chunk start with `3.2 Proof of Value (continued)`. The score didn't change, but the answer went from listing 1 of 6 accepted proofs to all 6. The eval couldn't see completeness, so I added required details per question (`must_include`).
- **"I was denied a claim, can I request a review?"** cited 6.3 (final appeal) instead of 6.2 (first appeal). Both are reasonable, so the test now accepts either. The test was too strict, not the model.

Uncovered questions: 5/5 correctly got the fallback. It never invented an answer to an out-of-scope question.

### Known failures
1. **"My frozen food spoiled, will USPS pay?" (4.3):** the perishables rule is one item in a long list of nonpayable cases, so its chunk is diluted. The question also asks "will they pay" while the rule says "not paid."
2. **"My box arrived crushed, how long do I have?" (1.4):** "crushed" doesn't match "damaged or missing contents." The larger model once answered with the waiting period for *lost* packages, which is wrong and could cost a seller their deadline. The smaller model says it doesn't know, which is the safer failure.
3. **"What documentation do I need to prove the value of my lost package?" (3.2):** "lost package" pulls in filing chunks instead of the proof-of-value section.

### Ideas to try next
- Rewrite the user's question into the rules' wording before searching
- Combine keyword search with embedding search
- Smaller chunks for long list sections like 4.3

---

### First agent loop
To get ready for the real agent, I wrote a tiny one from scratch in `agent_demo.py`, with one tool (`lookup_shipment`), fake shipment data, and no framework.

How it works:
1. Send the conversation plus the tool list to the model.
2. If the reply is a tool request, my code runs the tool and adds the result to the conversation. The model never runs code itself; it only asks.
3. Repeat until the model gives a final answer, or stop after 5 rounds with a clear "please review manually" message so a stuck loop can't burn through my request limit.

The order matters: the assistant's tool request has to go into the conversation before the tool's result, because the API matches each result to the request that asked for it.

Test results:
- "Was shipment 123 damaged, and when was it mailed?" → called the tool and answered with the real status and date.
- "Can you check shipment 999?" → called the tool, got "not found," and said so instead of making something up.
- "What's 2 + 2?" → answered with no tool call. The model decided on its own that it didn't need one.

That last one is the difference between this and my RAG code. In `rag.py`, my code always searches and then answers. Here, the model decides what to do next.

---

## Next
The real agent: look up a seller's shipments, check their documents against the USPS rules, and draft claims that wait for a person's approval.