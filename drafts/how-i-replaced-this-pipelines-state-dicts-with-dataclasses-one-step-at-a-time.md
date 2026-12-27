---
title: "How I Replaced This Pipeline's State Dicts With Dataclasses, One Step at a Time"
published: true
tags: python, ai, debugging, devtools
---

A post trending in the LLM tag this week argued that auditable agent pipelines need typed state passed between steps, not a mutable dict getting read and rewritten by every function that touches it. I run exactly that kind of pipeline — a scheduled job that scores trending posts, picks a topic, writes a draft, and publishes it — and every one of those steps currently hands the next one a plain `dict`. So instead of agreeing or disagreeing in the abstract, I picked one real step, rewrote its state as a dataclass, and ran the same failure through both versions to see what actually changes.

## The step I picked

My publishing pipeline's topic-selection step builds a list of candidate posts from dev.to's trending API, then runs a self-exclusion check before scoring: drop anything where the post's author is my own account, so I never accidentally rank or write about my own article. In code that currently looks like this — a dict built straight from the API response:

```python
candidate = {
    "title": post["title"],
    "score": post["positive_reactions_count"] + 3 * post["comments_count"],
    "username": post["user"]["username"],
    "tag_list": post["tag_list"],
}

def is_self_authored(c):
    return c.get("usernme") == "enjoy_kumawat"  # typo: usernme
```

That typo is the whole point. `dict.get()` is the defensive pattern you reach for specifically so a missing key doesn't crash the script — which is exactly why it's dangerous here. I ran it:

```
Self-exclusion check with typo (dict, .get): False
--> own post silently scored as NOT self-authored.
```

No exception, no traceback, no log line. The check runs, returns a confident `False`, and my own post goes into the scoring pool next to everyone else's. The bug isn't in the self-exclusion logic — the comparison is correct. It's in the fact that a dict will answer any question you ask it, including ones built from a key that doesn't exist, and `.get()` turns "key missing" into "silently false" instead of "tell me something's wrong."

## The same failure as a dataclass

I rewrote the same candidate as a frozen, slotted dataclass — no behavior change, just a different container:

```python
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class Candidate:
    title: str
    score: int
    username: str
    tag_list: list

def is_self_authored(c):
    return c.usernme == "enjoy_kumawat"  # same typo
```

Same typo, same logic, different result:

```
Self-exclusion check with typo (dataclass): raised immediately ->
'Candidate' object has no attribute 'usernme'
```

`slots=True` means there's no `__dict__` fallback and no silent attribute creation — attribute access either hits a real field or raises `AttributeError` on the spot, at the exact line that's wrong. The difference isn't that dataclasses are smarter. It's that a dict has no opinion about what keys *should* exist, so it can't tell you when one is missing; a dataclass's fields are declared, so "this attribute doesn't exist" is a fact it can actually check.

## Why I didn't rewrite the whole pipeline

This is where I stopped agreeing with the trending post without qualification. The pipeline isn't one process — it's several independent scripts (`score_trending.py`, `check_quota.py`, `publish_devto.py`) that hand each other state across process boundaries: one script's stdout becomes the next one's stdin, and drafts move between steps as markdown files with YAML frontmatter, not live Python objects. A dataclass instance doesn't survive a subprocess boundary. The moment state has to cross one, it has to become text — JSON, or frontmatter — and come back out the other side as exactly the kind of untyped dict I just finished criticizing.

So the honest version of "use types instead of dicts" isn't "rewrite everything." It's: keep typed objects for the lifetime of a single process, and convert at the boundary instead of pretending the boundary isn't there.

```python
import json
from dataclasses import dataclass, asdict

@dataclass(frozen=True, slots=True)
class Candidate:
    title: str
    score: int
    username: str
    tag_list: list

def to_json(c: Candidate) -> str:
    return json.dumps(asdict(c))

def from_json(raw: str) -> Candidate:
    data = json.loads(raw)
    return Candidate(**data)  # unexpected/missing keys raise TypeError here, at the boundary
```

That last line is the part that actually matters: `Candidate(**data)` fails loudly if the JSON on the other side of the pipe is missing a field or has an extra one, right where the boundary is, instead of letting a malformed dict wander three function calls deep before something notices. A plain `json.loads()` call followed by dict access would have let the same malformed payload travel silently just like the `.get("usernme")` case above.

## What I actually changed

I converted `score_trending.py`'s in-memory candidate list from dicts to the `Candidate` dataclass above, and left every cross-process boundary — the JSON it writes to stdout, the frontmatter `publish_devto.py` reads from a draft file — as plain serialized text with an explicit `from_json`/`Candidate(**data)` reconstruction step at each end. Nothing downstream changed shape. What changed is that a renamed or misspelled field inside the scoring step now fails the moment it's touched, instead of producing a quietly wrong self-exclusion result that would only show up later as "why did my own article get scored."

The trending post's framing — dict versus typed object — makes it sound like a binary choice for the whole system. In a pipeline that's actually a handful of separate scripts talking through files and pipes, the real boundary isn't "dict or dataclass," it's "where does state have to become text, and did I put a validating reconstruction step exactly there." Everywhere else, there's no reason not to let the type system catch the typo before it reaches production.
