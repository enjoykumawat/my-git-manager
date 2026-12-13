---
title: Does the Diagnosis Always Take Longer Than the Fix? I Measured It Across 56 Logged Bugs
published: true
tags: debugging, python, ai, productivity
---

A post went around recently claiming AI-written code takes about 30 seconds to write and 3 hours to debug. The number is obviously anecdotal — nobody timed it with a stopwatch — but the shape of the claim is one most people who ship AI-assisted code recognize immediately: the fix is short, the understanding-why-it-broke part is long. I don't track wall-clock time on my own bugs either, so I couldn't just check whether 30-seconds-to-3-hours holds for me. But I do keep a structured bug log for my two active projects, and it turns out that log already contains a cheaper, falsifiable version of the same question.

## What the log actually looks like

Every entry in `bugs.md` for my-git-manager (an MCP server) follows the same four-part shape, enforced by habit rather than a schema:

```
### <date> - <one-line summary>

- **Issue**: what broke, how it was noticed, what verified it was real
- **Root Cause**: why it broke, often with a live repro
- **Solution**: the actual code change
- **Prevention**: what to check next time
```

56 entries, five months, two projects. Issue and Root Cause are where the diagnosis lives — what you'd be doing during those 3 hours. Solution is where the fix lives — what you'd be doing in those 30 seconds. Prevention is reflection, not part of either, so I left it out of the measurement.

That split isn't something I invented for this article. It's just how the log has always been written, because "what broke" and "why" are genuinely different questions from "what changed," and conflating them in one paragraph made old entries hard to skim. The side effect is that the log has been quietly recording a proxy for diagnosis-time-vs-fix-time for months without anyone asking it to.

## The measurement

Word count isn't elapsed time. But within one log, written in a consistent format, by the same person, the length of the diagnosis prose next to the length of the fix prose is at least a real signal about where the *effort* went — not because more words always means more hours, but because a one-line fix described in one line and a one-line fix described in four paragraphs are telling you different things about how much had to be figured out first.

```python
import re

text = open("docs/project_notes/bugs.md", encoding="utf-8").read()
entries = re.split(r"\n### ", text)[1:]

def section(label, entry):
    m = re.search(
        rf"\*\*{label}\*\*:\s*(.*?)(?=\n- \*\*|\Z)", entry, re.DOTALL
    )
    return m.group(1).strip() if m else ""

ratios = []
for e in entries:
    diag = len(section("Issue", e).split()) + len(section("Root Cause", e).split())
    fix = len(section("Solution", e).split())
    if diag and fix:
        ratios.append(diag / fix)

ratios.sort()
print(f"{len(ratios)} entries")
print(f"median ratio: {ratios[len(ratios)//2]:.2f}")
print(f"mean ratio: {sum(ratios)/len(ratios):.2f}")
print(f"min/max: {min(ratios):.2f} / {max(ratios):.2f}")
```

No stub, no mock, no sample data — it reads the real file. Run against the actual 56-entry log right now:

- 56/56 entries had both a diagnosis and a fix section long enough to compare
- median diagnosis:fix word ratio: **2.1x**
- mean ratio: **2.42x**
- summed across the whole log (9,654 diagnosis words vs. 4,904 fix words): **1.97x**
- 29 of 56 entries have a diagnosis more than twice as long as the fix
- only 3 of 56 have a fix description *longer* than the diagnosis

That last number is the one I didn't expect going in. I assumed there'd be more entries where the fix was the long part — a big refactor, a multi-file change, something genuinely complicated to implement even once you understood it. There are a few (the highest fix-to-diagnosis entry involved rewriting an `--selftest` block to drive a real async MCP call path instead of a stub), but they're rare. Across five months and two unrelated projects, "the explanation is longer than the patch" won 53 times out of 56.

## The outliers are more interesting than the average

The highest ratio in the log — roughly 13x — is an entry where a system-prompt hardening pass had been applied to one script (`git_commit.py`) and never ported to its near-identical sibling (`server.py`'s `generate_commit_message`). The diagnosis has to explain *why* two functions that look like they should behave the same way didn't, which takes real paragraphs. The fix, once found, was copying a block of code from one file to the other — a handful of words to describe.

The lowest ratio — about 0.83x — is almost the opposite: a stale link to a nonexistent GitHub username in an old article, caught and described in a couple of sentences, where the "fix" (edit the link, verify the new one resolves) ended up taking more words to narrate than the bug itself did to explain. Simple bugs with a slightly fussy verification step can flip the ratio the other way; it isn't a law, it's a tendency.

## What this is actually evidence for

I'm not claiming this proves AI-written code specifically is slower to debug than to write — my log doesn't tag which fixes originated from AI-generated code versus my own, and conflating the two would be a different, weaker article than the one this data supports. What it does support is narrower and, I think, more useful: *if you already keep a bug log with separate diagnosis and fix sections, you can check whether the "fixes are fast, understanding is slow" intuition holds for your own work without installing a time tracker or trusting your memory of how long anything actually took.* Fifty-six independently-written entries, across five months, showing the same skew 53 out of 56 times, is a more durable signal than one person's memory of "that one took 3 hours."

The actionable version of this isn't "write more verbose bug reports." It's: if your log already separates *what broke and why* from *what changed*, you already have the data. The script above is ten lines and reads a file you were going to write anyway. The thing worth checking isn't the absolute ratio — that'll vary by codebase and by how verbose you write — it's whether the skew in your own log is consistent enough, across enough entries, that it stops being a vibe and starts being something you can point at.
