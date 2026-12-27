# ClaimBack PRD

**Author:** Sidhya Ganesh
**Status:** In development, v1 launch planned for early January 2027
**Last updated:** December 26, 2026

---

## 1. Summary
ClaimBack finds money that carriers owe small online sellers. It reads a seller's shipments, spots packages that were lost, damaged or arrived with something missing, checks each one against the USPS claim rules, and tells the seller what to do while there's still time. When a claim qualifies, it drafts it. The seller approves every claim before anything happens.

## 2. Why I'm building this
During my PM internship at Pattern, I found that we were losing millions of dollars in carrier reimbursements because shipping documents were missing. When a package was lost and we had no proof we'd sent it, that money was gone. Pattern had people and systems to catch this. A seller packing orders in their spare room doesn't.

The money is real, but it's spread across lots of small cases. A single lost $40 package isn't worth an hour of reading USPS rules, so most sellers never file. ClaimBack makes each claim cheap enough to be worth it.

## 3. Who it's for

**Primary: the solo seller.** Runs a Shopify or Etsy shop, ships 100 to 500 packages a month, mostly USPS. Does the shipping themselves between everything else. Hears about a lost package as one annoyed customer message, sends a replacement and moves on. Has never filed a USPS claim, or tried once and gave up.

**Secondary: the small team.** 2 to 5 people, 500 to 2,000 packages a month. One person handles fulfillment and customer service. They know claims exist, but filing is nobody's job, so it happens only when a package is expensive.

**Not for (yet):** large sellers with their own ops team, Amazon FBA sellers (Amazon handles those reimbursements), and anyone shipping mostly with UPS or FedEx.

## 4. The problem, step by step
Here's what happens today when a package goes wrong, and where money gets lost:

| Step | What the seller does today | Where it breaks |
|---|---|---|
| 1. Something goes wrong | Customer emails "never got it" or "it arrived broken" | Treated as a customer service problem, not a refund |
| 2. Seller fixes it for the customer | Sends a replacement or refunds the order | The seller now eats the cost, and nobody thinks about the carrier |
| 3. Seller thinks about filing | Maybe weeks later, if the item was expensive | Often past the deadline (60 days for damage) or too early (lost packages need 15 days) |
| 4. Seller reads the rules | USPS DMM 609 is long and full of exceptions | Easy to give up, or to file something that gets denied |
| 5. Seller gathers proof | Receipt, proof of value, photos, the original box | The box is in the trash and the invoice is hard to find |
| 6. Seller files | Fills out the USPS form | Wrong reason or missing documents, so the claim is denied |

ClaimBack's job is to move steps 3 to 6 earlier and make them nearly free: catch the problem the day it shows up, say exactly what's needed, and have the claim drafted before the deadline.

## 5. Goals and non-goals

**Goals for v1**
- Catch every eligible shipment while there's still time to file
- Tell the seller exactly which document is missing and how many days they have
- Draft claims that follow the rules and cite them, so they're likely to be accepted
- Keep the seller in control, with every claim approved by a person

**Non-goals for v1**
- Submitting claims to USPS automatically
- Carriers other than USPS
- Amazon FBA reimbursements, bulk claims for large mailers, or anything involving payments
- Deciding whether to file. ClaimBack recommends, and the seller decides

## 6. Requirements

**P0: needed for launch**
| # | Requirement | Notes |
|---|---|---|
| 1 | Import shipments from a CSV | Covers Shopify, Etsy and Pirate Ship exports |
| 2 | Find problem shipments | Lost, damaged or missing contents |
| 3 | Check eligibility against the USPS rules | Deadline, insurance, required documents, perishables. Done in code, not by the model |
| 4 | Show one verdict per shipment | Can file now, needs documents, must wait, or can't be claimed |
| 5 | List missing documents with days left | Most urgent first. Flag 7 days or fewer |
| 6 | Cite the rule behind every answer | For example [1.4] or [3.2] |
| 7 | Draft claims | Only when the seller asks. Saved as pending approval |
| 8 | Seller approval | Rechecks eligibility at approval time, in case the deadline passed |
| 9 | Answer rules questions | From the USPS rules only. Says so if the answer isn't there |
| 10 | Login, with each seller seeing only their own data | |

**P1: soon after launch**
- Understand messy seller notes ("customer says box was crushed, mug in pieces") with a trained classifier
- Email reminders before deadlines
- Export a claim as a ready-to-submit packet
- Dashboard of money found, filed and recovered

## 7. Trust and safety requirements
ClaimBack works with real business data and drafts claims for money, so these aren't optional:
- **A person approves every claim.** Approval isn't something the AI can do. It's a separate step only the seller can take.
- **Rules are decided in code.** The model explains verdicts. It never decides them.
- **No invented facts.** No made-up amounts, dates or documents. Missing information is flagged.
- **Sellers only see their own data.** The seller ID comes from the login, never from the model.
- **Instructions hidden in notes are ignored.** Shipment notes are treated as data. Tested with a prompt-injection case.
- **Everything is logged.** Every tool call and draft goes to an audit log.

## 8. How it works

```mermaid
flowchart LR
    A[Seller uploads CSV] --> B[(Postgres)]
    B --> C[Agent]
    C -->|tool calls| D[Eligibility rules in Python]
    C -->|rules questions| E[RAG over USPS rules<br/>ChromaDB]
    C -->|messy notes| F[Note classifier<br/>DistilBERT]
    D --> G[Draft claim<br/>pending approval]
    G --> H[Seller reviews and approves]
    C --> I[(Audit log)]
```

| Layer | Choice | Status |
|---|---|---|
| Agent | Python tool-calling loop on Groq (gpt-oss-20b), 6 tools, max 8 rounds | Built |
| Rules | Eligibility checks in Python, each verdict paired with its rule | Built |
| Rules Q&A | Section-based chunks of USPS DMM 609, ChromaDB, cosine search | Built |
| Notes classifier | Fine-tuned DistilBERT, compared against an LLM baseline | In progress |
| Database | Postgres with SQLAlchemy and Alembic | Planned |
| API | FastAPI | Planned |
| Frontend | React, TypeScript, Tailwind | Planned |
| Login | Clerk | Planned |
| Deploy and CI | Railway, Vercel, GitHub Actions | Planned |

**Why rules live in code and not the model:** eligibility has hard cutoffs (day 60, day 15, insured or not). A model can get those wrong a few percent of the time, and a wrong "yes, file this" costs the seller time and trust. Code is right every time and can be tested. The model does what it's good at: reading the question, explaining the answer in plain words and pointing to the rule.

## 9. Data model (v1)
- **Seller:** id, name, login
- **Shipment:** id, seller, tracking number, service, mailing date, status, last scan, contents, category, declared value, insured, insurance amount, destination type, documents on hand, seller note
- **Claim:** id, shipment, reason, amount, cited rules, status (pending approval, approved), created and approved times
- **Audit event:** time, seller, tool, inputs, result

## 10. How I'll know it's working

| Metric | Why it matters | Target |
|---|---|---|
| Dollars found per seller per month | Whether it's worth using | Measure in pilot |
| Claim acceptance rate | Whether drafted claims actually get paid | Above 80% |
| Caught before deadline | Whether it finds problems in time | Above 90% |
| Time to file | From flagged to ready for approval | Under 5 minutes |
| Rules Q&A accuracy | Whether answers are right and cited | 16/19 today, aiming for 18/19 |

**Quality checks I run before every release**
- Unit tests for the rules, drafting and approval (no model calls)
- A rules eval: 19 questions, including 5 the rules can't answer
- An agent eval: real seller questions run against the live model, checked in code for blank replies, missing urgent shipments, citation format, leaked internal text and unrequested drafts
- A prompt-injection test

## 11. Risks

| Risk | What I'm doing about it |
|---|---|
| The model says something wrong with confidence | Verdicts come from code. Answers must cite a rule. Evals check every release |
| A seller trusts a draft that gets denied | Drafts list the rule and documents behind them, and the seller approves each one |
| USPS changes its rules | Rules are in one file and one module, so updates are small. Evals catch regressions |
| Sellers' data leaks to another seller | Seller ID comes from login only. Tested |
| Messy real data breaks imports | CSV importer validates every row and reports bad ones instead of crashing |
| Sellers don't come back | Deadline reminders by email (P1) |
| Running costs | Small model, low reasoning effort, token use tracked per request |

## 12. Rollout
1. **Now:** agent, rules, evals and guardrails working on synthetic data
2. **Early January:** database, API, login and web app deployed
3. **Pilot:** 1 to 3 real sellers, starting with someone I know from Pattern, using an anonymized export
4. **After the pilot:** measure dollars found and acceptance rate, then decide on reminders and the next carrier

## 13. Known limitations
- USPS only
- Perishable spoilage is hard to spot from structured data alone. The classifier is meant to help
- COD shipments aren't handled yet. Lost Priority Mail Express COD needs 15 days, not 7
- A military shipment imported without a destination type is treated as domestic

## 14. Open questions
- Will sellers upload a CSV, or does this need a Shopify integration to get used?
- How much would a seller pay: a flat monthly fee, or a share of what's recovered?
- Should ClaimBack ever submit claims for the seller once trust is built, or always stop at a draft?
- Which carrier is worth adding second?