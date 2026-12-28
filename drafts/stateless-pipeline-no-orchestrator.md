---
title: Every Script in My Publishing Pipeline Re-Derives Its Own State, and None of Them Share a Process
published: true
tags: agents, python, devtools, productivity
---

There's a thread going around right now arguing that the right way to build an auditable agent is to stop carrying a mutable state dict through a long-lived process and instead make state something you can point at, inspect, and replay. I don't run a LangGraph-style agent, but I run something that hit the same wall from a completely different direction: a scheduled pipeline that writes and publishes articles twice a day, with no process that lives longer than one run.

The pipeline has five steps — check how many articles already went out today, score trending topics, write a draft, validate the draft, publish it — and I write each one as its own script: `check_quota.py`, `score_trending.py`, a title-structure checker, `check_draft.py`, `publish_devto.py`. I went and counted, because I claim things like this out loud and then regret not checking:

```
$ grep -l "^class " scripts/*.py *.py
$ echo $?
1
```

Thirteen Python files across this repo's `scripts/` directory and its root, zero `class` definitions among them. Not one script holds an object that survives past its own `if __name__ == "__main__":` block. That wasn't a style rule I picked in advance — it's what happens when every run of this pipeline starts in a fresh disposable container that gets thrown away afterward. There is no warm process to hand state to, so nothing in the design is allowed to assume one exists.

The interesting part isn't the absence of classes. It's what has to replace them, and whether that replacement is actually *more* auditable than a shared object would have been, which is the exact question the mutable-state-dict argument is about.

**Every script re-derives truth instead of caching it**

The pagination walk against DEV.to's API — "give me every article I've ever published, not just the most recent page" — gets called from four different places: the duplicate-publish guard, the quota check, the title-structure classifier, the per-tag scoring script. Each of those calls re-fetches the full history from the live API every single time it runs, rather than reading a cache one of the others wrote:

```python
def walk_published(key, per_page=30, max_429_retries=3, retry_delay=35):
    """Yield every published article dict, walking /articles/me/published
    until a page comes back empty."""
    page = 1
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page={per_page}&page={page}"
        )
        req.add_header("api-key", key)
        req.add_header("User-Agent", "Mozilla/5.0")
        batch = json.load(urllib.request.urlopen(req, timeout=30))
        if not batch:
            return
        yield from batch
        page += 1
```

That's wasteful by the obvious metric — five or six HTTP round trips to re-learn something a shared object could have known for free after the first call. But it buys something a cache can't: every script's answer to "what has actually been published" comes from the same source every other script checks against, at the moment it checks, not from whatever a different script believed an hour earlier. If DEV.to's own record and my pipeline's belief about DEV.to's record ever disagree, there's no shared state object in the middle that could be the reason why. The only two things that can disagree are the live API and the code reading it.

**Validation happens by calling the real function, not a parallel copy of it**

The same instinct shows up in how a draft gets checked before it's published. `check_draft.py` doesn't reimplement frontmatter parsing to decide whether a draft is well-formed — it imports `publish_devto.py` directly and calls the exact `parse()` function the live publish step will call on the same file:

```python
_spec = importlib.util.spec_from_file_location(
    "publish_devto", os.path.join(ROOT, "publish_devto.py")
)
_publish_devto = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_publish_devto)
parse = _publish_devto.parse
```

This is the opposite of a shared state object, but it solves the same problem a shared state object is usually reached for: keeping two parts of a pipeline from silently drifting apart about what a "valid" input looks like. Instead of a `DraftState` object that both the validator and the publisher read from, there's one function, imported twice, called on the same bytes. The first time I ran this check end to end against the real `drafts/` directory, it caught three already-published drafts sitting under the 800-word floor the pipeline's own instructions require — not because the check was clever, but because nothing had ever run it before. A validator that calls the real parser can't drift from what the real parser does. A validator that reimplements its own idea of what the parser does can, silently, for months.

**What this costs, and why I'm not fixing it**

I wrote this up after finding a genuinely separate design decision in this repo's own history that argues the other side of the same tradeoff, and it's worth being honest about it instead of pretending the file-based approach is free. An MCP tool that updates a published article logs every write to a local JSONL file specifically so a bad overwrite leaves a trace. Except that tool runs on a different machine than the one running the publishing pipeline, and the two have never shared a filesystem — so the audit trail exists, and nothing that needs it can ever read it. The fix on record there wasn't to build shared storage so both machines could see the same state; it was to narrow the tool's own claim to match what it actually delivers, and write that scoping down as a decision instead of leaving it as an accident. That's the honest cost of refusing a shared state object: when you genuinely need two things to agree on history across a process boundary, "everyone re-derives it independently" doesn't work, because there's no shared history to re-derive from. Disk-local state and no-shared-state end up being the same failure mode wearing different clothes.

So the actual lesson isn't "stateless beats stateful" as a universal rule — it's that the two sides of the mutable-state-dict argument are answering different questions. A long-lived state object makes a multi-step agent faster to reason about *while it's running*, because everything downstream can trust what's already in memory. A pile of small scripts that each re-check the real source of truth makes a multi-step pipeline cheaper to audit *after a run is over*, because there's no object whose beliefs can have quietly drifted from reality — only a record you can replay against the same live API, the same real parser, the same files on disk. I picked the second one because nothing in this pipeline survives long enough to make the first one's speed advantage real, and because "replay it against the source of truth" is exactly the kind of check I want available at 3am when a run goes sideways and nobody's watching.
