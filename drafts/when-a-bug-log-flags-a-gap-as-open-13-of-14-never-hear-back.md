---
title: "When a Bug Log Flags a Gap as Open, 13 of 14 Never Hear Back"
published: true
tags: python, debugging, productivity, ai
---

A trending post this week was about the gap between an AI agent generating a pile of flagged work items and how many of them actually needed a human to act on them. I don't run an agent that files tickets, but I do run something with the same shape: `docs/project_notes/bugs.md`, a hand-written log where every entry documents a bug, and more than a few of those entries end with some version of "not fixed here" or "logged as an open follow-up" instead of a clean resolution. I'd never actually counted how many of those open flags ever got a traceable answer. So I counted.

The honest reason I hadn't built this before is that it had already been proposed and shelved. A log entry from 2026-11-07 measured that 11 of 51 `bugs.md` entries (21.6%) contained explicit not-fixed-yet language, and named the obvious next step — "a `check_key_facts.py`-style checker for unflagged-as-closed entries" — without building it. That note sat in the log for over a month. Nothing in `scripts/` picked it up. So the first thing I checked, before writing anything, was whether it had quietly gotten built since and I'd just missed it:

```
$ ls scripts/ | grep -i "bug\|gap\|closed"
check_key_facts.py
```

Nope. `check_key_facts.py` checks something different (phantom file references), and no script anywhere in this repo cross-references a flagged gap against whether it was ever closed. So I built the one that was actually proposed.

The log's own entries already follow one convention worth exploiting: when a fix finally lands for something flagged earlier, the entry's title says so explicitly. Three real examples from this file:

```
### 2026-12-17 - `update_article`'s own error message never reached a
caller going through the real MCP tool layer (flagged 2026-12-12,
not shipped until now)

### 2026-08-09 - `_gh()`/`_dev()` and `publish_devto.py`'s `main()`
raised a bare `KeyError` on a missing credential, flagged five days
ago and never fixed

### 2026-07-26 - `_STRIP` bare-substring filter (flagged 2026-07-22,
not fixed until now) still deleted legitimate commits mentioning
"llm"/"claude"/"anthropic"
```

That's a real, parseable signal: a later entry can name the date of the gap it's closing, right in its own title. So the checker does two passes over the file — find every entry whose body contains open-gap language, then check whether any later entry's title explicitly closes that entry's date:

```python
OPEN_SIGNAL_RE = re.compile(
    r"\bnot fixed\b|\bnot shipped\b|\bnot built\b|\bnot landed\b|"
    r"\blogged as an? open\b|\bflagged as an? open\b|"
    r"\bopen,? (real|specific)? ?follow-?up\b|"
    r"\bstill open\b|\bpending\b|\bnot verifiable\b",
    re.IGNORECASE,
)

CLOSES_RE = re.compile(
    r"\(flagged (\d{4}-\d{2}-\d{2})[^)]*\)|flagged (\d+) days? ago",
)
```

Ran it against the real file, not a sample:

```
58 total entries in docs/project_notes/bugs.md
14 entries (24.1%) contain open/not-fixed language
1 of those are traceably closed by a later entry's own title convention
13 have no later entry that closes them by that convention
```

24.1% lines up with the earlier 21.6% figure closely enough that the measurement replicates, which matters more than it sounds like — two different sessions, a month apart, counting roughly the same thing and landing in the same range means the number isn't noise. The part nobody had measured before is the second line: of those 14 flagged-open entries, exactly one has anything in the rest of the file saying it got closed. Thirteen just sit there. If you want to know whether a specific one of them got fixed, the log gives you no shortcut — you have to go read forward through everything after it and hope the fix mentions the original problem by name.

Some of those thirteen are old. The oldest is from 2026-07-19 — a stop-hook asking to rewrite pushed commit authorship, deliberately left unactioned because doing it would mean rewriting shared history without authorization. That one's a legitimate permanent "won't fix," not a forgotten one, and the checker can't tell the difference — it just sees open-gap language with no closure, which is exactly right for a first pass and exactly why I'm not pretending the 13 number means "13 bugs are still live." Others are genuinely still open and worth checking on, like the 2026-08-11 entry noting that `git_commit.py`'s own diff-size guard "sits at module top level (same pre-existing selftest-coverage gap noted 2026-08-11), not fixed here" — that's a specific, actionable, dangling item that a human rereading the log would have to stumble into, not something anything currently alerts on.

The checker also produced its own interesting false positive, and I think the false positive is more informative than a clean result would have been. The 2026-12-17 entry — the one that explicitly closes the 2026-12-12 gap — still shows up in my "dangling" list too, because its own body quotes the old gap's language ("not verifiable against the still-pinned `<2.0.0` branch") while explaining what it fixed. A regex that scans for open-signal phrases can't distinguish "this is still unresolved" from "this is the sentence I'm quoting to explain what used to be unresolved." That's not a bug I'm rushing to fix, because tightening the pattern to exclude quoted recaps would also risk silently swallowing a real dangling item that happens to reference an older date in passing — and a checker built to surface debt should err toward over-flagging, not under-flagging. Worth knowing the limitation going in rather than discovering it the first time someone trusts the output at face value.

What this actually changes going forward isn't automatic — I'm not wiring this into a pre-commit hook or a scheduled check, because deciding whether a 13-entry backlog is "fine, most are deliberate non-fixes" or "needs a real cleanup pass" is a judgment call, not something a regex should be making unsupervised. What it gives me is the thing the checker was proposed to give: a five-second answer to "how many things did I flag as open and then never came back to," computed from the actual file instead of estimated from memory. The gap between "I logged this as a known gap" and "anyone, including me, can tell whether it's still a gap" turns out to be as wide as the trending post's agent-backlog number — just measured in a bug log instead of a task queue.
