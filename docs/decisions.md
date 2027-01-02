# Design decisions

Each decision: what I chose, why, what I gave up, and what I'd change at scale.

## 1. The rules decide, the model explains

**Chose:** every verdict (file, ask for documents, wait, refuse), deadline and payout comes from plain Python written from the USPS manual. The agent calls that code as tools and explains the result. It never decides.

**Why:** claims are money and deadlines. An LLM is great at reading a question and writing a clear answer, and unreliable at applying dozens of rules exactly the same way every time. Every time I let the model do math or make a call the rules should have made, it got it wrong. It told a seller to gather photos for an uninsured shipment, and it said 12 days left on a claim with 43. The fix was never a better prompt. It was handing the model the answer.

**Gave up:** every new rule has to be written as code, and I can't just point the model at a new policy document.

**At scale:** the same split, with the rules versioned and tested against USPS's own examples, and a person reviewing rule changes.

## 2. DistilBERT first, the LLM only when it's unsure

**Chose:** a fine-tuned DistilBERT model labels seller notes. When it's less than 95% sure, the note goes to an LLM.

**Why:** the numbers. DistilBERT alone scored 0.895 macro F1, the LLM alone 0.958, and the router 0.947 while sending only 26% of notes to the LLM. That's most of the accuracy for a quarter of the cost and calls. The classifier only advises: it can flag "worth a second look," never change a verdict.

**Gave up:** about 0.01 F1 against LLM-only, plus a model to train and maintain.

**At scale:** the gap is worth paying to close only if missed claims cost more than LLM calls. I'd measure that with real sellers before deciding.

## 3. Label notes when they come in, and save the label

**Chose:** each note is labeled once: ahead of time for the demo data, at upload for a seller's own data. The label is saved on the shipment. Pages read the saved label.

**Why:** PyTorch makes a server huge and slow to wake, so production doesn't run it. The server also sleeps when idle and starts fresh every time it wakes, so anything only kept in memory would get labeled over and over. Labeling at the door fixes both.

**Gave up:** if I improve the model, old labels don't update until I relabel.

**At scale:** a background job that relabels when the model changes, and a version number on each label.

## 4. Postgres with migrations, not JSON files

**Chose:** shipments, sellers and claims in Postgres on Neon, with SQLAlchemy and Alembic migrations. Tests and the eval still use JSON files, on purpose.

**Why:** two sellers approving claims at the same time on JSON files means lost writes. Postgres gives real transactions and unique rules (like one account per Clerk user). Migrations run on every deploy, so production's tables are always current and I never handle the production password.

**Gave up:** two storage paths to keep in sync. This caused a real bug (see the "two sources of truth" postmortem).

**At scale:** drop the JSON path for the app and keep a small test database instead.

## 5. Clerk for sign-in, every query scoped to one seller

**Chose:** Clerk handles sign-up and sign-in. The API checks the signed token on every request (signature, issuer, expiry, and which site it was issued for), maps the Clerk user to a seller, and every query filters by that seller. A first sign-in creates an empty account.

**Why:** building login myself is the riskiest way to spend time. Scoping every query to one seller is what actually keeps sellers' data apart, and it's tested, including that one seller can't approve another's claim.

**Gave up:** a dependency on Clerk, and Clerk's development mode for now, which shows a small banner.

**At scale:** a Clerk production instance on a custom domain.

## 6. Tagged shipment IDs instead of a new database key

**Chose:** uploaded and sample shipments get a short seller tag (`SHP-1001-a3f9c1`), because shipment IDs have to be unique across all sellers.

**Why:** real sellers' IDs collide constantly. The proper fix makes the key (seller, shipment ID) and changes the claims table to match, which touches every query. Tagging solved the collision in an hour.

**Gave up:** sellers see a tag on their IDs.

**At scale:** the proper key. This is the first thing I'd change with real users.

## 7. A person approves every claim, and ClaimBack never files

**Chose:** the agent can draft, never approve. Approved claims open a filing packet: the USPS form's fields filled in, the files to upload, the deadline, and a link to USPS.com.

**Why:** a claim filed on bad information gets denied and wastes the seller's time, and USPS doesn't offer regular sellers a public way for apps to file. Sellers file from their own USPS.com account anyway, so the most useful thing ClaimBack can do is make filing there quick.

**Gave up:** full automation.

**At scale:** export approved claims in USPS's bulk claims format for high-volume sellers.

## 8. An eval that grades real answers, on fake data

**Chose:** `evaluate_agent.py` asks the agent five real questions and checks its actual answers: the right shipments, urgent ones flagged, refusals backed by a rule, no internal wording, no invented days, and honesty about drafts that already existed. It's forced onto JSON data with a pinned date.

**Why:** unit tests check my code; the eval checks the model's behavior, which changes with every prompt tweak. It caught four real bugs on its first runs. Forcing fake data matters because it once ran against the real database (see the postmortem).

**Gave up:** each run costs real API calls and takes about two minutes because of rate limits.

**At scale:** run it on every pull request that touches the agent, and track scores over time.

## 9. Railway with a small install and sleeping services

**Chose:** two Railway services (the API and the website), both sleeping when idle. Production installs only what it needs (no PyTorch), and the start command runs migrations, builds the rules index, then starts the API.

**Why:** a portfolio project with little traffic shouldn't cost money sitting idle.

**Gave up:** the first visit after a quiet spell takes about 25 seconds while the rules index rebuilds.

**At scale:** keep the index on a volume, or build it into the image, and keep one instance awake.
