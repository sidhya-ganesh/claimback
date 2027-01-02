# Postmortem: approved and rejected claims still showed as eligible

**Date:** Dec 31, 2026. **Where:** my dev database, no real sellers. **Fixed:** same day.

## What happened
I approved one claim (SHP-1021) and rejected another (SHP-1057), then asked the agent to "draft claims for everything that's eligible." It said it had drafted both, and gave a reason for the rejection that it made up ("the seller's note indicated a problem"). I rejected it myself, for no reason at all.

## Impact
The agent told a seller something false twice: that it drafted claims it didn't, and why a claim was rejected. With real sellers, that's the kind of answer that makes someone stop trusting the tool. It could also have let a rejected claim get drafted again.

## How I found it
By using the app. The answer and the claims list didn't match.

## Timeline
1. Saw the mismatch and assumed the claims list was stale and needed reloading.
2. Checked that against the screen: the list showed approved and rejected correctly, so it matched the database. The wrong part was what the agent said.
3. Traced why the rules still called both shipments eligible, and found the field they were reading.
4. Fixed, tested, and confirmed with the agent.

## Root cause
`check_eligibility` decided whether a claim already existed by reading an `existing_claim` field on the shipment. That field was copied from my seed data when I moved to Postgres and was never updated. Claims made in ClaimBack live in a separate claims table, so as far as the rules knew, those shipments never had a claim. Two places held the same fact, and only one was kept up to date.

## Fix
- `check_eligibility` now asks the claims storage directly, which works the same with the database and the JSON files the tests use.
- Approved and rejected claims block a new draft, with the real reason ("You already approved a claim for this shipment"). A pending draft doesn't block, because approving it re-runs the eligibility check.
- `existing_claim` stays, but now only means a claim filed outside ClaimBack.
- A test: after approving or rejecting, the shipment is refused and "draft everything" skips it.

## What I changed so it doesn't happen again
My first idea was to also update `existing_claim` whenever a claim changes. That would have kept two copies of the same fact, and the next bug would be whichever code path forgot to update one. I now look for one source of truth before adding a way to keep two in sync. Later, the eval got a check that the agent never calls an old draft new.

## Lesson
The symptom pointed at the frontend, and the cause was a data question three layers down. Checking my first guess against what was actually on screen is what moved me off it.
