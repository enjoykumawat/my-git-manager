---
title: Between My Headless Publishing Run and My Interactive Desktop Session, the Safety Checks Don't Match
published: true
tags: ai, agents, claudecode, devtools
---

I run the same small project two different ways, and for a long time I assumed that was just a deployment detail — same code, same DEV.to account, same GitHub token, just two different places it happens to execute. It isn't. The two modes need genuinely different safety mechanisms, and realizing why made me a lot more suspicious of advice that treats "agent in a terminal" and "agent in an interactive workspace" as interchangeable deployment choices for the same logic.

The project is a small Developer Presence MCP server plus a scheduled publishing pipeline. Here are the two modes:

**Interactive mode.** A `FastMCP` server (`server.py`) running locally, wired into Claude Desktop. I sit at my machine, ask it to look at a DEV.to article, review a proposed change, and tell it to go ahead. A human is physically present at the moment the write happens.

**Headless mode.** The exact scheduled task that writes this article. A fresh cloud container spins up twice a day, runs an agent session with no human watching, and calls `publish_devto.py` directly. Nobody reviews anything before it POSTs.

Same account, same write operations in spirit (create or change a DEV.to article), same underlying HTTP calls. But the two paths ended up with completely different gates, and once I actually laid them side by side, the difference wasn't an inconsistency to fix — it was the correct response to two different failure modes.

## The interactive gate: did you mean it, and is it still true

`update_article` is the tool the interactive session calls to edit a live article. Overwriting a published article's title or body is effectively irreversible — DEV.to keeps no version history — so the function can't just fire the PUT. Here's the shape of the gate, straight from `server.py`:

```python
live_content_write = before.get("published") and ("title" in article or "body_markdown" in article)
fingerprint = _article_fingerprint(before)

if live_content_write and expected_fingerprint is not None and expected_fingerprint != fingerprint:
    return {
        "applied": False,
        "reason": "stale — the live article changed since the diff you approved "
                  "was generated; re-preview and re-approve against the current "
                  "content before writing",
        "fingerprint": fingerprint,
    }

if live_content_write and not confirm:
    return {
        "applied": False,
        "reason": "article is currently published — title/body_markdown changes "
                  "require confirm=True (DEV.to has no version history to undo this)",
        "fingerprint": fingerprint,
    }
```

Two separate questions, not one. `confirm=True` answers "did the caller mean to do this" — a human looked at a diff and said yes. `expected_fingerprint` answers a different question: "is the thing you approved still what's actually live." The fingerprint is a hash of the article's current title and body, handed back in the preview response; pass it back on the confirmed call and a write that landed in between your preview and your approval gets refused instead of silently clobbering whatever changed.

This design only makes sense because a human is in the loop. The whole mechanism assumes someone looks at a preview, pauses, and then decides — the gate's entire job is making sure nothing moved during that pause. There's no retry logic here, no backoff, no idempotency check. If the PUT fails, the human sees the error and decides what to do next. That's fine, because they're right there.

## The headless gate: has this already happened

`publish_devto.py`, called twice a day with nobody watching, has none of that. It can't ask for `confirm=True` — there's no one to answer. Instead it has `already_published()`, which runs before every publish attempt:

```python
def already_published(key, title):
    page = 1
    articles = []
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page=30&page={page}"
        )
        req.add_header("api-key", key)
        try:
            batch = json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError:
            return None  # server answered — nothing to verify against
        except urllib.error.URLError as e:
            raise RuntimeError(
                f"already_published() could not verify against dev.to ({e.reason}) "
                "— refusing to publish blind"
            ) from e
        if not batch:
            break
        articles.extend(batch)
        page += 1
    for a in articles:
        if a.get("title") == title:
            return a.get("url")
    return None
```

This exists because a POST can succeed on DEV.to's side and still leave the client with nothing but a timeout — the acknowledgment just never arrives. In interactive mode that's a minor annoyance: the human sees the hang, checks the DEV.to dashboard, and decides whether to retry. In headless mode, the task-level instruction is "if 429, wait 35 seconds and retry" — and a retry after an ambiguous failure is exactly how you get two live copies of the same article unless something checks first. So the check walks the account's entire published history by title before ever attempting a write, and it fails *loudly* (raises, doesn't publish) on `URLError` specifically, because that's the ambiguous case — the one where a previous attempt might already have landed.

Notice what's missing compared to the interactive gate: no fingerprint, no staleness check, no "are you sure." Nobody reviews a diff here, so there's nothing to compare against. The entire gate is "would this create a duplicate," because duplication from an unsupervised retry is the actual risk in this mode, not an uninformed overwrite.

## Where the headless version still loses

The idempotency check isn't actually complete, and the gap tells you something. There's a real time-of-check-to-time-of-use window between the GET that confirms a title isn't published yet and the POST that publishes it. If two invocations of the whole pipeline ever overlapped — a run that hangs past the next scheduled firing, say — both could pass the "not published yet" check and both would post. This was found, reproduced with an actual two-thread race against a stubbed API, and deliberately left unfixed: a local lock file does nothing across two separate fresh containers that don't share a filesystem, and there's no DEV.to idempotency-key support to lean on instead. The honest fix needs the scheduler to guarantee non-overlapping runs, which isn't something this script can enforce from inside itself.

Compare that to the interactive side, where the equivalent race — two sessions editing the same article at once — isn't a gap in the code at all. It's closed by the fingerprint check, because the human-in-the-loop pause is exactly where that check gets exercised: a stale fingerprint just means someone else moved the article while you were looking at it, and the gate refuses instead of guessing.

## The actual takeaway

"Confirm before an irreversible write" and "check whether this already happened before writing" sound like they're reaching for the same thing — don't make a mistake you can't undo — and it's tempting to build one generic guard and use it everywhere. They're not the same mechanism, though, and porting one into the other's execution context breaks something specific:

- Put a `confirm=True`-style gate on a headless pipeline, and it just blocks forever waiting for an approval nobody's there to give.
- Put a pure idempotency check on an interactive tool with no fingerprint, and a human can carefully review stale content, approve it, and overwrite someone else's more recent edit without the system ever noticing — the thing it was built to prevent would still slip through.

The deployment mode isn't just an operational detail layered on top of the same logic. It changes which failure the safety mechanism actually needs to catch, which means it changes what the mechanism has to check. If you're choosing between a terminal-driven agent and an interactive one for the same task, that's the question worth asking before the UX question: when this write goes wrong, is a human going to be there to notice, or does the code have to notice for them? The answer should decide the shape of the guard, not the other way around.
