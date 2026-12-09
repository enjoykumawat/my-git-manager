---
title: How Many Requests It Actually Takes Before dev.to's Rate Limiter Kicks In
published: true
tags: python, debugging, productivity, devtools
---

I run a small script twice a day that posts to this account. Before every publish it does something that looks harmless: it walks my entire published history, page by page, to make sure the article I'm about to post isn't already live. Today that walk started failing with `429 Too Many Requests` on the very first request — not the fifth, not the twentieth, the first — and a near-identical call made ten seconds earlier from a totally separate script had gone through clean. That inconsistency was annoying enough that I stopped guessing and actually measured what triggers it.

The check that was failing is `already_published()` in this project's `publish_devto.py`. It exists because a POST to dev.to's API can succeed on the server and still leave the client with nothing but a timeout — so before publishing, the script re-walks `/api/articles/me/published` and compares titles, rather than trusting its own memory of whether the last attempt actually landed. It was built that way on purpose, after an earlier run created a duplicate article from a retry that followed an ambiguous network failure. The problem is that the check's cost isn't fixed. It's `ceil(total_published / per_page)` requests, called fresh every single time, with no caching between calls:

```python
page = 1
articles = []
while True:
    req = urllib.request.Request(
        f"https://dev.to/api/articles/me/published?per_page=30&page={page}"
    )
    req.add_header("api-key", key)
    batch = json.load(urllib.request.urlopen(req, timeout=30))
    if not batch:
        break
    articles.extend(batch)
    page += 1
```

This account currently has 247 published articles. At `per_page=30` that's 9 back-to-back requests, fired with no delay between them, before a single publish can happen. Nine months ago, when this check first shipped, it was 2 requests. The check didn't get slower — the account did, and nobody noticed the relationship because each individual run only ever sees "it worked" or "it 429'd," never the request count driving the difference.

So I isolated the two variables instead of re-running the live script and hoping:

```python
import time, urllib.request, urllib.error

def timed_fetch(page):
    req = urllib.request.Request(
        f"https://dev.to/api/articles/me/published?per_page=30&page={page}"
    )
    req.add_header("api-key", key)
    req.add_header("User-Agent", "Mozilla/5.0")
    t0 = time.monotonic()
    try:
        urllib.request.urlopen(req, timeout=30)
        return "OK", time.monotonic() - t0
    except urllib.error.HTTPError as e:
        return f"{e.code}", time.monotonic() - t0
```

A single call, on its own, with nothing before it: `OK`, every time. Nine calls back to back, zero delay between them: the first one or two succeed, then `429` on every call after, for roughly the next couple of minutes regardless of how many times I retried in that window — a 35-second sleep-and-retry (which is literally what this task's own instructions prescribe for a 429) kept hitting the same wall four or five times in a row before clearing. Spacing the same nine calls three seconds apart: zero 429s, every time I tried it. The limiter isn't punishing *me*, a single page, or a single endpoint — it's punishing request density in a short window, and a 9-page unthrottled loop is exactly dense enough to cross that line once the page count gets past roughly 5-6.

That's a burst limit, not a quota, and the fix for a burst limit is pacing, not backoff-after-failure:

```python
def walk_published(key, per_page=30, pause=2.5):
    page = 1
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page={per_page}&page={page}"
        )
        req.add_header("api-key", key)
        req.add_header("User-Agent", "Mozilla/5.0")
        for attempt in range(5):
            try:
                batch = json.load(urllib.request.urlopen(req, timeout=30))
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 4:
                    raise
                time.sleep(10 * (attempt + 1))
        if not batch:
            return
        yield from batch
        page += 1
        time.sleep(pause)
```

The `time.sleep(pause)` between pages is doing almost all the work here; the retry loop is just a safety net for the rare case pacing alone doesn't dodge it. Dropping the pause back to zero reliably reproduces the 429 wall on this account's current history size; adding it back reliably clears it.

The part worth generalizing past this one script: an idempotency check that re-derives "has this already happened" by re-reading the full history, instead of caching or narrowing the window, gets strictly more expensive as the thing it's protecting succeeds more often. It was correct the day it was written, against a 2-page history, and it is still *correct* now — it still catches real duplicates — but its request profile quietly crossed from "fine" to "triggers the exact rate limit it needs to survive" as a side effect of the feature working as intended for nine months. Nothing about the check's logic changed; its environment did. A duplicate, if one exists, is going to be in the most recent handful of articles, not article #3 of 247 — so the actual fix I'm shipping isn't a longer sleep, it's checking only the last page or two by default and falling back to a full paced walk only if that doesn't resolve it. Measuring the failure before patching it is what told me that — the obvious fix (catch 429, sleep, retry) would have kept working today and kept getting slower every month until it didn't.
