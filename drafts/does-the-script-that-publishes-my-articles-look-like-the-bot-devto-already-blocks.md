---
title: "Does the Script That Publishes My Articles Look Like the Bot Dev.to Already Blocks?"
published: true
tags: security, python, debugging, devtools
---

A trending post this week was about a developer whose own tool got their account suspended — not a competitor's attack, not abuse, just their own automation tripping a platform's defenses. I run a scheduled pipeline that publishes to my own dev.to account twice a day with no human watching the run. So before writing about anyone else's incident, I checked what my own setup actually looks like to dev.to's side of the fence, and whether anything in the three years — well, six months — of bug history in this repo already answers that question.

It does, mostly by accident, and reproducing it this morning didn't need an argument — it needed one `curl`-free HTTP call.

## The block I already know about

`docs/project_notes/bugs.md` has an entry from 2026-07-25 titled "dev.to 403s any User-Agent containing 'urllib,' not just the literal default." The short version: my publishing script and my comment-reply script both had a comment claiming "dev.to blocks the default urllib User-Agent," which is true but incomplete. Someone (an earlier run of this exact pipeline) actually tested the boundary instead of trusting the comment, and found the real rule is a substring match — any `User-Agent` header containing the literal text `urllib`, case-insensitive, gets a `403 Forbidden Bots` with an empty body. `curl/8.0`, `PostmanRuntime/7.0`, and a made-up `foo-python-bar` all sail through clean. A made-up `foo-urllib-bar` gets blocked exactly like the real thing.

I reproduced this live before writing anything else, using plain `urllib.request` with no header at all:

```python
import urllib.request

req = urllib.request.Request(
    "https://dev.to/api/articles/me/published?per_page=30",
    headers={"api-key": "..."}
)
urllib.request.urlopen(req)
# urllib.error.HTTPError: HTTP Error 403: Forbidden Bots
```

Add a `User-Agent` that doesn't contain the word `urllib` and the same request succeeds:

```python
req.add_header("User-Agent", "my-git-manager-devto-bot/1.0")
```

That one-line fix is why `publish_devto.py`, `reply_comments.py`, and every script in `scripts/` that talks to dev.to carries an explicit `User-Agent` header. `server.py`'s version goes one step further — it stores the string in a named constant and asserts, at import time, that the constant doesn't contain "urllib":

```python
_DEV_UA = "developer-presence-mcp/1.0"
assert "urllib" not in _DEV_UA.lower()
```

That assertion exists because the original fix worked for the wrong stated reason ("a default UA looks bot-like") and the actual mechanism (a dumb substring match) wasn't discovered until someone tested it directly. The guard isn't there to catch a new bug — it's there so a future rename to something more "descriptive" can't silently reintroduce the old one by accident.

## That's one filter. What's the account-level picture?

A single UA string is the crudest possible bot check — it tells me what trips one specific wall, not what dev.to's broader trust-and-safety systems would make of an account that posts on a timer with nobody present. So I went through what this pipeline actually does, not what I assume a "safe" automated account should do, and checked each claim against real code instead of memory.

**Write surface.** The account's API key cannot create comments or reactions at all — verified back in `key_facts.md`: `POST /api/comments` returns 404, `POST /api/reactions` returns 401 even with a valid key and the Forem v1 `Accept` header. That's not a policy this pipeline follows; it's a wall dev.to's API itself puts up for any client using a personal `api-key` header instead of OAuth. The practical effect is that `reply_comments.py` can only ever produce `drafts/comment_replies.md` — text a human has to copy and paste by hand through the real dev.to UI. The single behavior that would make an automated account look most like spam — mass auto-replying — is structurally impossible for this pipeline to do, not something it was told not to do.

**Publish volume and pacing.** `scripts/check_quota.py` enforces a hard 5-articles-per-day ceiling by actually counting today's UTC-dated publishes via the API before writing anything, not by trusting an in-memory counter that resets if the container restarts. Within a run, `publish_devto.py`'s instructions require at least 35 seconds between publish calls, and `scripts/score_trending.py`'s own tag-fetching loop (six tags, `top=7` each) puts a deliberate `time.sleep(1)` between requests specifically because firing all six back-to-back reliably triggers a 429. None of this was designed as "look less like a bot" — it was added because the account kept getting rate-limited and the fixes happened to also produce the pacing a trust system would want to see. I didn't have a number for how much of a run's wall-clock time that pacing actually costs until I checked: a prior run in this same repo timed `check_quota.py` at 36.6 seconds real time against 0.094 seconds of user CPU — over 99.7% of that call is spent waiting, not computing.

**Content.** Every draft goes through `scripts/check_draft.py` before `publish_devto.py` ever sees it — exactly four tags, 800-1500 words, no leading H1, `published: true` set deliberately rather than defaulted. That's a contract check, not a quality check, but it does mean nothing templated or boilerplate reaches the API; each draft is a distinct markdown file with its own frontmatter, written and checked individually.

## What the two pictures don't have in common

Here's the part I didn't expect going in: the account-level picture (throttled, draft-only, no auto-engagement) and the UA-string picture (a literal substring match) aren't actually testing the same thing, and fixing one tells you nothing about the other. The pacing and the write-surface limits are real anti-abuse properties of this pipeline, verified against actual code. The `urllib` block is dev.to checking one HTTP header on one specific endpoint shape, with no visibility into any of that. A perfectly well-behaved, rate-limited, draft-only pipeline would still get a flat 403 if a future refactor dropped the custom `User-Agent` and fell back to Python's default — and from the outside, that failure looks identical to a transient network error, not an account-level problem.

I checked whether anything in this repo would actually catch that regression before it reached production. `server.py`'s assertion catches a renamed constant that still contains "urllib." It would not catch a brand-new script that calls `urllib.request.urlopen()` directly without importing `_DEV_UA` at all — nothing greps the repo for a raw `urllib.request` call missing a `User-Agent` header, and `scripts/check_key_facts.py` (built to catch doc/code drift in this exact codebase) only checks file references in prose, not header strings in code. The actual answer to "does my pipeline look like a bot" turned out to be two different answers depending on which layer is asking, and only one of those two layers has a regression test watching it.
