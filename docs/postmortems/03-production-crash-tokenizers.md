# Postmortem: production crashed on its first deploy because of a library version

**Date:** Jan 1, 2027. **Where:** production, before anyone used it. **Down for:** about 8 minutes.

## What happened
The first production deploy ran the database migrations fine, then crashed while building the search index over the USPS rules:

```
AttributeError: 'tokenizers.Tokenizer' object has no attribute 'enable_truncation'
```

The server never became healthy, so the site had no working API.

## Impact
None for users, since nobody was using it yet. It blocked the launch for one fix-and-redeploy cycle.

## How I found it
Railway's health check kept failing, and the server logs showed the error coming from ChromaDB's built-in embedding model.

## Timeline (Pacific time)
- 5:25 pm: first deploy starts. Migrations succeed.
- 5:28 pm: crash while building the rules index.
- 5:30 pm: root cause found and fix written.
- 5:34 pm: fix merged, Railway redeploys automatically, health check passes, 62 rule sections indexed.

## Root cause
To keep the production server small, I split the requirements. Production stopped installing PyTorch and `transformers`, which only the note classifier needs. But on my laptop, `transformers` had been quietly holding `tokenizers` to an older version. Without it, pip installed the newest `tokenizers`, which no longer has a function ChromaDB's embedder calls. My laptop and CI still installed everything, so every test passed on a setup that production no longer matched.

## Fix
Pinned `tokenizers` to the same range `transformers` allows (`>=0.22,<0.23`) in the production requirements.

## What I changed so it doesn't happen again
- When I remove a package, I check what it was pinning for the packages I kept.
- Follow-up: a CI job that installs only the production requirements and builds the rules index, so a mismatch like this fails a pull request instead of a deploy.

## Lesson
Removing a dependency can change the versions of the ones you kept. "Tests pass" only means something if the tests run on what production actually installs.
