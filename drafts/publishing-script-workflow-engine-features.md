---
title: "How My Publishing Script Picked Up a Workflow Engine's Features Without Trying To Be One"
published: true
tags: python, devtools, agents, productivity
---

There's a post doing well this week arguing that agent infrastructure is quietly reinventing workflow engines — retries, idempotency keys, state machines — the hard way, one bespoke script at a time, instead of just using Temporal or Step Functions. I read it and went and actually counted what's true of my own setup, because I run a small scheduled pipeline that publishes DEV.to articles twice a day, and I was fairly sure it would embarrass me.

It did, a little. `publish_devto.py` is about 170 lines of stdlib-only Python with no framework in sight, and it has, without anyone designing it that way on purpose, four things a workflow engine gives you by default.

**1. An idempotency check before the irreversible action.** The actual failure mode this guards against: a POST to DEV.to's API can succeed on their end and still leave my client with nothing but a timeout, because the response never makes it back. If my task-level retry logic (or me, re-running a stuck job) just re-sends the same POST, I get two live articles with the same title. So before any publish, the script walks every page of my own published history looking for an exact title match:

```python
def already_published(key, title):
    for page in range(1, 50):
        data = get(f"/api/articles/me/published?per_page=30&page={page}")
        if not data:
            return None
        for a in data:
            if a["title"] == title:
                return a.get("url")
        time.sleep(0.3)
```

That's an idempotency key, just keyed on title instead of a UUID I generate up front. It works because titles are unique in this pipeline's design, but it's doing the same job a `client_request_token` does in a Step Functions `StartExecution` call — stop a retry from duplicating a side effect that already landed.

**2. A gate in front of the step that can't be undone.** My MCP server's `update_article` tool can rewrite the title and body of an article that's already live. DEV.to keeps no version history, so a bad write there isn't "fix it in the next commit," it's gone. The tool doesn't just execute — on a write to live content it returns a preview and requires a second call with `confirm=True` to actually send the PUT:

```python
if published_now and (title_changing or body_changing) and not confirm:
    return {"preview": diff, "fingerprint": _article_fingerprint(before), "applied": False}
```

That's a manual approval step, the same shape as a Step Functions `waitForTaskToken` or a Temporal signal that blocks a workflow until a human or another system says go. I didn't set out to build an approval gate; I set out to stop one specific kind of accident, and ended up with the pattern anyway because the pattern is just what "don't let an irreversible step fire without someone meaning it" looks like in code.

**3. Optimistic concurrency on top of the gate.** The gate above has a gap by itself: `confirm=True` proves the caller meant to write, but says nothing about whether the article is still in the state the caller reviewed when they decided to confirm. If someone edits the article in between the preview and the confirm call, the confirmed write still fires against stale assumptions. The fix is the same thing a database's `WHERE version = ?` clause does:

```python
def _article_fingerprint(before):
    basis = "\x1f".join(f"{f}={before.get(f)!r}" for f in ("title", "body_markdown"))
    return hashlib.sha256(basis.encode()).hexdigest()[:16]
```

A caller that previewed can pass the fingerprint back on the confirm call; if the live article's fingerprint has moved since, the write refuses instead of silently clobbering someone else's intervening edit — line 614 of `update_article` checks `expected_fingerprint != fingerprint` and fails closed regardless of `confirm`. I went back to that line specifically to write this paragraph, half-expecting to find the check was still just a value sitting in the preview response with nothing on the write path actually comparing it — that was the original bug (bugs.md, 2026-08-15: the confirm call re-fetches the article fresh and *has* the evidence it changed, it just never used to look). It isn't that anymore; the comparison got wired in as part of the same fix. The idempotency check and the confirm gate came first chronologically, the fingerprint comparison came later closing a gap found after the fact — which is the realistic order these show up in a hand-rolled pipeline: one incident, one patch, repeat, instead of all three arriving together as library defaults.

**4. Backoff on a rate-limited dependency.** DEV.to's API returns 429 under load, and my task-level retry logic waits 35 seconds and tries again rather than hammering it — fixed backoff, not exponential, because I've only ever seen single, isolated 429s here and a fixed wait has been enough. That's the one piece where I'd actually reach for infrastructure instead of hand-rolling further: if this pipeline ever starts seeing 429s cluster instead of occur in isolation, fixed backoff stops being enough and I'd want real jittered exponential backoff, which is a known amount of code I haven't needed yet.

None of this is an argument for building a bespoke workflow engine, and it's not an argument for ripping it all out and adopting Temporal for a script that publishes a handful of articles a day either — that would be trading 170 readable lines for an external dependency, a worker process, and a new way for the pipeline to fail, to solve a scale problem I don't have. It's narrower than that: the four patterns above are checks that specific, logged incidents in this repo's own bug history (a timeout-then-retry duplicate, an unconfirmed overwrite of live content, a stale-edit clobber) each forced into existence one at a time, in whatever shape the failure happened to arrive in. A workflow engine would have handed me three of those four for free, as named primitives, before I ever hit the bug that taught me I needed them. The one lesson worth taking from the comparison: when you notice your own script growing an idempotency key, a human-confirm gate, and a version check, that's not scope creep — it's the exact signal that you've crossed into territory a workflow engine already has a name and a tested implementation for, whether or not you reach for one.

For a pipeline this size, hand-rolling the four patterns stays the right call. The actual discipline isn't avoiding the patterns — it's noticing when you've built enough of them that the next one should come from a library instead of from the next incident.
