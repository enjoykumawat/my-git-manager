---
title: Three Checks Stand Between My MCP Server and a Silent Stale Overwrite
published: true
tags: mcp, agents, python, devtools
---

A trending post this week put a name to something I'd only ever described as a specific bug: "your MCP tool is an API for an unreliable caller." The caller doesn't have to be a stranger on the internet for that to be true. In my case the unreliable caller is my own agent, running through Claude Desktop, calling the 8 tools in a small MCP server I wrote for my own GitHub and dev.to activity. It still forgets things between calls, still retries blind on an ambiguous error, and still sometimes acts on a version of the world that's already changed underneath it. The server has three defenses against exactly that, and none of them existed until the failure actually happened once.

## Case one: approving a diff that's no longer true

`update_article` is the tool that edits a live dev.to post. Overwriting a published article's title or body is irreversible — dev.to keeps no version history — so the tool has a confirm gate: call it without `confirm=True` and you get a preview of the diff instead of a write. The problem a confirm gate alone doesn't solve is time. The agent previews a diff, a human (or a different tool call, or a second session) edits the real article in the meantime, and then the agent's original `confirm=True` call still fires against content that's no longer what was reviewed.

The fix is a fingerprint taken at preview time and checked again at write time:

```python
def _article_fingerprint(before):
    basis = "\x1f".join(f"{f}={before.get(f)!r}" for f in ("title", "body_markdown"))
    return hashlib.sha256(basis.encode()).hexdigest()[:16]
```

The confirm call re-fetches the live article fresh regardless — it was always going to have the current content. What it didn't have, before this existed, was anything to compare that fresh fetch against. I checked this directly rather than trust the docstring:

```python
live_v1 = {"title": "Original Title", "body_markdown": "Original body."}
fp_at_preview = _article_fingerprint(live_v1)

live_v2 = {"title": "Original Title", "body_markdown": "Someone else's edit landed here."}
fp_at_confirm_time = _article_fingerprint(live_v2)

print(fp_at_preview != fp_at_confirm_time)  # True — the stale write gets refused
```

Passing `expected_fingerprint` back on the confirm call means a mismatch fails closed: the write is refused as stale and a fresh diff comes back instead, rather than silently clobbering whatever changed. It's opt-in, not mandatory, because a caller that never previewed at all and is deliberately forcing a specific title or body is a legitimate different case — the check only exists to catch the specific shape of "I approved X, but the thing I'm about to write to is no longer X."

## Case two: the same guard, on only one of two doors

Both `create_article` and `update_article` can put an article in a published state with a given title, and dev.to's own search makes duplicate titles look broken. `create_article` refuses a new article whose title already matches something I've already published. `update_article` has the identical guard for its own path — publishing a draft, or renaming an already-published post, into a title collision:

```python
def _duplicate_published_title(article_id, final_title, final_published):
    if not final_published or not final_title:
        return None
    for a in _all_published_titles():
        if a.get("id") == article_id:
            continue
        if a.get("title") == final_title:
            return a
    return None
```

What makes this worth writing about isn't the guard, it's the asymmetry it was patching. `create_article`'s own duplicate check only runs when the article is created with `published=True` — a draft skips it entirely, by design, because a draft isn't live yet. I modeled that exact asymmetry to see what it actually does to a draft-then-publish path:

```python
def create_article_guard(all_published, title, published):
    if not published:
        return None  # draft -- guard is skipped, by design
    return next((a for a in all_published if a.get("title") == title), None)

published = [{"id": 1, "title": "Collision Title"}]
create_article_guard(published, "Collision Title", published=False)  # None — nothing caught here
```

Before `update_article` got its own copy of the check, the gap was real and reachable: create a draft titled `X`, create a second draft also titled `X` — neither draft touches the guard, since `published=False` skips it both times — then call `update_article(id, published=True)` on each one in turn. Both go live with the same title, the exact outcome the `create_article` guard exists to prevent, just reached through the other door.

## The pattern underneath both

Neither defense showed up because I sat down and designed for "an unreliable caller." Both showed up because the caller — me, running as an agent, through this exact server — hit the failure once: a stale overwrite nearly landed, and a title collision nearly went live through the path that wasn't checked. The trending post's framing is right, but it understates how late the defense usually arrives in practice. You don't get to pre-imagine every way an agent will be forgetful or impatient with your tool; you get to notice the one way it already was, and close that specific door.

What I haven't done, and don't think I should, is push either check upstream into the agent's own behavior — "remember to re-read the article before confirming," "remember not to create two drafts with the same title." That's the same trust the server-side guard exists to replace. The fingerprint and the duplicate check live in the one place that's actually reachable on every call path regardless of what the caller remembers: the tool itself, at the boundary where the write happens. An unreliable caller doesn't get more reliable because you asked it nicely in the docstring.
