# ClaimBack

**Find the claims USPS owes you.** ClaimBack checks a small online seller's shipments against the USPS claim rules, tells them which lost, damaged or half-empty packages they can get money back for, and drafts the claims for them to approve.

**Try it:** https://web-production-c7e886d9.up.railway.app. Sign up and click "Try sample data." No setup needed. (The first visit after a quiet spell takes about 25 seconds while the server wakes up.)

## Why I built it

At Pattern, an e-commerce company that runs marketplace operations for big brands, I worked on the problem of reimbursements lost to missing shipping documents. When a shipment went missing and we couldn't prove it was sent, we couldn't claim the money back. Pattern could put a team and tooling on that problem. A small seller shipping out of their apartment can't: the rules are long, the deadlines are short, and the money quietly expires.

ClaimBack is the cheap, careful version of that fix for independent sellers. Everything in this repo uses made-up shipment data.

## What it does

- **Checks every shipment** against the USPS rules: can you file, which papers are missing, how many days are left, and the most you can get back, with the rule section for each answer.
- **Answers questions in plain English,** like "Is anything urgent?", and drafts the claims you can file.
- **Reads seller notes** to catch claims the tracking status hides, like a package marked delivered that the customer never got.
- **Keeps you in charge:** drafts wait for your approval, and approved claims come with the USPS form filled in and a checklist of files to upload. ClaimBack never files anything itself.

## How it works

The AI explains; the rules decide. AI models are good at reading messy notes and answering questions, and bad at following a long rulebook exactly, so each part does the job it's good at:

1. **Notes get read once.** A DistilBERT model I fine-tuned on seller notes labels each note when it comes in, and a larger LLM checks the ones it's unsure about. The label is saved, so no page load ever runs the model again.
2. **The rules decide.** Plain Python, written from the USPS Domestic Mail Manual (section 609), makes every verdict: file now, ask for documents, wait, or refuse.
3. **The AI explains.** An agent on Groq answers questions by calling the rules code as tools, and cites rule sections it finds with a search over the manual. It can't change a verdict.
4. **A person approves.** Claims are drafts until the seller approves them.

The reasoning behind each choice is in [docs/decisions.md](docs/decisions.md).

## Results

**The agent:** an eval asks the agent real seller questions and grades its actual answers: right shipments mentioned, urgent ones flagged, refusals backed by a rule, no internal wording, no made-up days. It passes **45 of 45 checks**. It found real bugs along the way, including the agent telling a seller to chase a claim on an uninsured shipment.

**The note reader:**

| Approach | Macro F1 | Notes sent to the LLM |
|---|---|---|
| TF-IDF baseline | 0.835 | 0% |
| Fine-tuned DistilBERT | 0.895 | 0% |
| **DistilBERT, with the LLM when under 95% sure** | **0.947** | **26%** |
| LLM only | 0.958 | 100% |

The router gets within about 0.01 of the LLM while sending it only a quarter of the notes.

**Cost:** about $0.0003 in AI costs per question. **Tests:** 200+ automated tests, run on every pull request.

## Built with

React, TypeScript and Tailwind; FastAPI; Postgres on Neon with SQLAlchemy and Alembic; Groq (gpt-oss-20b); ChromaDB; a fine-tuned DistilBERT; Clerk for sign-in; Railway, with the services sleeping when idle.

## Run it locally

You'll need Python 3.12, Node, a Postgres database (Neon's free tier works), a Groq API key and a Clerk app.

```
pip install -r requirements-dev.txt
cp .env.example .env            # then fill in DATABASE_URL, GROQ_API_KEY and CLERK_ISSUER
alembic upgrade head
uvicorn api:app --reload
```

In another terminal:

```
cd frontend
npm install
echo "VITE_CLERK_PUBLISHABLE_KEY=pk_test_..." > .env.local
npm run dev
```

Then open http://localhost:5173, sign up, and try the sample data.

The command-line agent and the eval use the JSON files in `data/`. Deadlines count from today, and the demo shipments were made for December 25, 2026, so pin the date: `CLAIMBACK_TODAY=2026-12-25 python agent.py`.

## What's where

| Path | What it is |
|---|---|
| `tools.py` | The rules: eligibility, deadlines, payouts, drafting, CSV import, filing details |
| `agent.py` | The agent loop, plus the code that adds rule citations, note warnings and missed claims to every answer |
| `api.py` | The API: sign-in, rate limits, and keeping sellers' data apart |
| `rag.py`, `chunk.py` | Search over the USPS manual |
| `classifier/` | Note reader: training, the router, and labeling notes ahead of time |
| `evaluate_agent.py` | The eval that grades the agent's real answers |
| `frontend/` | The website |
| `BUILD_LOG.md` | Every decision and bug, day by day |
| `docs/` | Design decisions and postmortems |

## Known gaps and what's next

- **Bulk filing for bigger sellers.** USPS has a bulk claims feature in its Business Customer Gateway; exporting approved claims in that format is the natural next step.
- **COD shipments** use a different waiting period that ClaimBack doesn't handle yet.
- **The first visit after a quiet spell is slow,** because the rules index rebuilds when the server wakes. A Railway volume would keep it.
- The agent can still say "I've drafted claims for every shipment" when one of them was drafted earlier.

## More

- [Build log](BUILD_LOG.md): the whole build, day by day
- [Design decisions](docs/decisions.md)
- Postmortems: [two sources of truth](docs/postmortems/01-two-sources-of-truth.md), [the eval ran on the real database](docs/postmortems/02-eval-used-the-real-database.md), [production crashed on a library version](docs/postmortems/03-production-crash-tokenizers.md)
