# Postmortem: the eval ran against my real database

**Date:** Dec 31, 2026. **Where:** my dev database. **Fixed:** same day, before any damage.

## What happened
I added two new checks to the agent eval and ran it. The results made no sense: two shipments showed up as "already approved," and the new question was skipped because nothing was eligible to draft. Those approvals only existed in my dev database, from testing the app earlier that day. The eval was supposed to run on fake JSON data.

## Impact
- **Nothing was written, but only by luck.** The eval's "start every question with no drafts" step only reset the JSON file. One question asks the agent to draft every eligible claim. On the real database, that would have written real draft claims into Postgres. It drafted nothing that run only because no shipment happened to be eligible.
- **The results were wrong.** Two failures were the eval's fault, not the agent's, and one question didn't run at all. If I'd trusted that run, I would have "fixed" the agent for problems it didn't have.

## How I found it
The output mentioned approvals I recognized from clicking around the app, in a run that should only have seen demo data.

## Root cause
My `.env` sets `CLAIMBACK_STORAGE=db` for running the app. The eval already pinned the date before loading anything, so `.env` couldn't change it, but it never pinned the storage mode. So it quietly read and could write the real database. Unit tests didn't have this problem, because their setup file forces JSON mode.

## Fix
- The eval forces `CLAIMBACK_STORAGE=json` before importing anything, the same way it pins the date.
- While fixing it, I found the eval also demanded a rule citation for refusals that have no rule (like "you already approved it"). It now only asks for citations when a refusal has a rule. I added a test.

## What I changed so it doesn't happen again
Anything that writes data now states which data it writes, at the top, instead of inheriting it from my `.env`. The unit tests, the eval and production each set their own storage mode explicitly.

## Lesson
A surprising result is a clue, not noise. The numbers looked off for a reason, and that reason was a much bigger problem than the checks I was adding.
