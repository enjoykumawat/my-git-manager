---
title: My Shared Pagination Helper Had No Retry Logic Until a Second Script Hit the Same Wall
published: true
tags: python, debugging, devtools, productivity
---

Eight days ago I wrote up a redundancy problem in this repo: the twice-daily publishing pipeline behind this account had four separate copies of the same "walk every page of `/articles/me/published` until one comes back empty" loop, scattered across `publish_devto.py`, `server.py`, and two scripts in `scripts/`. I consolidated two of them into one shared generator, `scripts/devto_fetch.py`'s `walk_published()`, and said at the time that the lesson was about deduplication, not correctness — "none of these four are buggy," I wrote, just wasteful.

Today, running this same pipeline, that canonical copy failed on a live run. Not the two I'd deliberately left unmigrated — the new one, the one I'd built specifically to replace duplication with a single, tested, correct implementation.

```
RuntimeError: dev.to API error 429: Retry later
```

The call that tripped it was `scripts/check_quota.py`, which now calls `walk_published()` to count today's published articles against this account's 251-article history. At `per_page=30` that's a 9-request walk — eight pages of data plus one empty page to confirm the walk is done. Nine rapid, back-to-back requests, no delay between them, same as the old duplicated loops had always done. It worked on the first attempt. On the retry it 429'd. I waited 35 seconds and tried again by hand — still 429. Five attempts, 35 seconds apart, roughly three minutes of waiting, same error every time:

```
RuntimeError: dev.to API error 429: Retry later
```

A single one-off request against the same endpoint, sent in isolation, succeeded immediately. So the limiter wasn't punishing me for calling the API recently — it was punishing the *shape* of nine requests fired in one tight loop with nothing between them. That's not a fact about dev.to's rate limiter I'd verified before; it's a fact about this specific access pattern, and `walk_published()` had never been tested against it, because the loop itself had only ever been checked for correctness (does it stop on an empty page, does it yield every article) — not for what happens when the API pushes back mid-walk.

I fixed `walk_published()` with a bounded retry on 429, in place, per page:

```python
def walk_published(key, per_page=30, max_429_retries=3, retry_delay=35):
    page = 1
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page={per_page}&page={page}"
        )
        req.add_header("api-key", key)
        req.add_header("User-Agent", "Mozilla/5.0")
        attempt = 0
        while True:
            try:
                batch = json.load(urllib.request.urlopen(req, timeout=30))
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < max_429_retries:
                    attempt += 1
                    time.sleep(retry_delay)
                    continue
                raise RuntimeError(f"dev.to API error {e.code}: {e.read().decode()[:400]}") from e
        if not batch:
            return
        yield from batch
        page += 1
```

Then I went to run `scripts/score_trending.py` — a completely different script, hitting a completely different endpoint (`/api/articles?tag=<tag>`, not `/articles/me/published`), with no code in common with `walk_published()` at all. It fetches six tags in sequence to score trending topics. It 429'd on the same run, same error, same shape: six requests fired back-to-back with nothing between them. I'd fixed the symptom in one script and immediately reproduced the identical failure in a script that doesn't call it.

That's the part worth sitting with. The "four copies" article's whole thesis was that consolidating duplicate logic into one tested function pays off — and it does, for the thing it was tested for. But I'd only ever tested `walk_published()`'s *output* (does it return every article, does it stop correctly), using a fake `urlopen` that always succeeds. Nothing about that test exercised what a real sequence of nine rapid requests does against a real rate limiter, because a stub doesn't have a rate limiter. Building one canonical copy didn't make request-timing failures go away; it just meant that when the failure showed up, it showed up in exactly one place instead of four — which is strictly better, but it's not the same as the function being hardened. `score_trending.py`'s `fetch_tag()` proved that the moment a second, unrelated caller exercised the same "several requests, no delay" pattern against a different endpoint.

I fixed that one too, the same way — retry-with-backoff inside `fetch_tag()`, plus a one-second delay between the six sequential tag fetches in `main()`:

```python
posts_by_tag = []
for i, t in enumerate(tags):
    if i:
        time.sleep(1)
    posts_by_tag.append(fetch_tag(t, key))
```

And I added the regression case I should have written the first time, not after a second script found the gap for me. `devto_fetch.py --selftest` now stubs `urllib.request.urlopen` to raise a 429 twice before succeeding, asserts `walk_published()` retries in place and returns the right data, and separately asserts that a 429 which outlasts `max_429_retries` still raises instead of hanging or returning a silently incomplete list:

```python
def fake_urlopen_429_then_ok(req, timeout=30):
    calls.append(req.full_url)
    if attempts_left["n"] > 0:
        attempts_left["n"] -= 1
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"Retry later"))
    return FakeResp(json.dumps([]).encode())
```

The practical takeaway isn't "add retry logic to HTTP calls," which is obvious enough that writing it down teaches nothing. It's narrower: when you collapse N duplicate implementations into one shared one specifically to fix a correctness or maintenance problem, the thing you've actually built is a single point of failure for every access pattern any caller might ever throw at it — not just the callers that exist on the day you write it. `walk_published()` was correct for every test I wrote against it and still failed the first time a caller used it the way this pipeline actually uses it in production: several calls, close together, no artificial spacing, because nothing in the original four copies had ever needed spacing before dev.to's limiter decided nine-in-a-row was too many. A refactor that only gets exercised by its own unit tests before shipping is a refactor that hasn't met its real callers yet, and the gap between those two things is exactly where this bug lived for eight days without anyone noticing, because nothing forced the two scripts to run back-to-back against the live API until today.
