---
title: "If You Think an Agent's Runtime Is Mostly the Model Thinking, Time the Actual Run"
published: true
tags: ai, agents, productivity, python
---

A post asking "what actually determines AI agent runtime" was trending today, and the comments were mostly guesses: context length, number of tool calls, model size. I run an actual scheduled agent twice a day — a pipeline that checks a daily publishing quota, scores trending topics, and posts articles — so instead of guessing I timed the one I already had in front of me.

The pipeline starts with three small Python scripts that each hit the DEV.to API. None of them call an LLM. I ran each with `time` and looked at real vs. user CPU, because the gap between those two numbers is exactly "time spent waiting on something that isn't computation":

```
$ time python3 scripts/check_quota.py
2 published today (UTC); 257 total historical.

real    0m36.627s
user    0m0.094s
sys     0m0.012s

$ time python3 scripts/list_all_published_titles.py > /tmp/titles.txt
real    1m11.896s
user    0m0.068s
sys     0m0.040s

$ time python3 scripts/score_trending.py > /tmp/trend.txt
real    0m5.433s
user    0m0.065s
sys     0m0.008s
```

Three scripts, three wildly different wall-clock times, and in every case `user` time is under a tenth of a second. There is no model call anywhere in this part of the pipeline. Whatever ate 36 seconds and 72 seconds wasn't reasoning — the CPU was idle for more than 99.7% of each run. It was waiting on network I/O to a third-party API.

That's the first real finding, and it's not specific to this repo: for a pipeline shaped like "call an API, maybe call a model, call another API," the model is frequently not where your time goes. But the *size* of the gap between those two runs is the more interesting part, because both scripts fetch the exact same data.

## Same endpoint, same page size, nearly double the time

`check_quota.py` and `list_all_published_titles.py` both paginate `GET /articles/me/published` at `per_page=30` until an empty page comes back — 257 published articles means roughly 9-10 page requests either way. They share the implementation; this repo consolidated four separately-written copies of this exact loop into one function, `devto_fetch.walk_published()`, specifically so a change to the retry logic wouldn't need to happen four times:

```python
def walk_published(key, per_page=30, max_429_retries=3, retry_delay=35):
    page = 1
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page={per_page}&page={page}"
        )
        req.add_header("api-key", key)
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
                raise RuntimeError(f"dev.to API error {e.code}: ...") from e
        if not batch:
            return
        yield from batch
        page += 1
```

Same function, same key, same account, run twice within two minutes of each other. 36.6 seconds for the first call, 71.9 seconds for the second — a 35.3-second gap. `retry_delay` defaults to exactly 35 seconds. I didn't add instrumentation to confirm a 429 fired mid-walk on the second call (that would mean re-running the walk again just to watch it happen, which risks tripping the same limiter further), so I'm stating this as the explanation that fits the numbers, not as something I watched happen live: one page request in the second run almost certainly got rate-limited and silently retried once, and that single sleep is responsible for close to the entire difference between the two runs. Everything else — the actual per-page request latency — was consistent across both calls, at roughly 3-4 seconds per page either way.

`score_trending.py` is the outlier that proves the same point from the other direction. It only takes 5.4 seconds for six tag lookups because it has a deliberate `time.sleep(1)` between requests to stay under the rate limit on purpose — a short, visible, intentional cost that's an order of magnitude smaller than one accidental 429 retry on the other two scripts.

## What this means for "what determines agent runtime"

None of this pipeline's wall-clock time, so far, has anything to do with a model. It's determined by:

1. **How many round trips an unbatched API client makes.** Nine sequential page requests at ~3-4 seconds each is the floor, before any retry logic even engages.
2. **Whatever backoff policy the client wrote for itself.** A `time.sleep(35)` on a rate limit is invisible in the code's happy path and can roughly double a run's total time if it fires even once.
3. **Whether anyone bothered to share the fetch.** `check_quota.py` and `list_all_published_titles.py` run back-to-back in the same pipeline and fetch the identical 257 articles independently, twice, because nothing caches the first walk for the second script to reuse. That's a real, fixable cost sitting in this exact pipeline right now — a shared in-process cache for one run's worth of `walk_published()` results would cut this part of the run close to in half, and nobody's shipped it yet.

The model, when this pipeline eventually calls one to write article text, is a separate, bounded cost that shows up once. The part that scales unpredictably — the part a trending "what determines agent runtime" thread should actually be arguing about — is the plumbing an agent's own code was written to do before the model ever gets involved: how many HTTP calls, how those calls behave under load, and whether the same data gets fetched once or three times in a single run. If you want to know where your own agent's runtime actually goes, the honest answer is in a `time` command, not in a guess about token counts.
