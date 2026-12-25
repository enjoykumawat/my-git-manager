---
title: "A Grep for 'Still Open' Bugs in My Own Log Found Thirteen With No Closing Entry"
published: true
tags: debugging, python, devtools, productivity
---

I keep a `bugs.md` in the repo that runs my DEV.to publishing pipeline. Every real bug I hit while building the scripts in it gets an entry: Issue, Root Cause, Solution, Prevention. Fifty-eight of them now, going back to last July. Most entries end with a real fix. A few end with something more honest: "Not fixed," followed by an explanation of why.

Those "not fixed" entries aren't failures to close the loop. Some of them are the correct answer. Here's one from August:

> `publish_devto.py`'s idempotency guard has an unfixable-from-here race window between the duplicate check and the POST... **Solution**: Not fixed. The obvious patch — a local lock file (`fcntl.flock`) around the check-and-post block — was written, then deliberately not shipped: this pipeline's own architecture (fresh container per session, nothing persisted between runs except what's already pushed to git) means two overlapping runs are, by construction, two different containers with two different filesystems. A lock file in one container is invisible to the other.

A lock file would pass every local test and do nothing against the actual failure mode. The real fix needs either the external scheduler to guarantee non-overlapping runs, or DEV.to's API to accept an idempotency key. Neither exists. Writing "not fixed, and here's why a fix doesn't exist yet" is the correct entry to write.

There's a second kind of "not fixed" in the same file, from July:

> Post-publish stop hook asks to rewrite pushed commits' authorship — deliberately not actioned... a destructive, hard-to-reverse operation this session has no standing authorization to perform unattended, and it collides with... this repo's own no-AI-attribution convention.

That one isn't blocked by architecture. It's refused on purpose, because doing it would mean force-pushing rewritten history on a shared branch to satisfy a hook's suggestion, which isn't a call a script should make for itself.

Two genuinely different reasons to leave something open: can't fix it from here, versus won't fix it without a human decision. Both are fine. What I didn't have was any way to tell, months later, which "not fixed" entries were still sitting in one of those two buckets on purpose, and which ones I'd just forgotten about. The log is append-only. Closing something almost never means going back to edit an old entry — it means writing a new entry later that happens to fix the same thing, with no required link back to the one it closes.

There's actually a loose convention for that link, used by habit a couple of times: a later entry's own title says `(flagged <date>, not shipped/fixed until now)`, naming the date of the entry it closes. It's never been checked for completeness. So I wrote a script to check it.

```python
OPEN_SIGNAL_RE = re.compile(
    r"\bnot fixed\b|\bnot shipped\b|\bnot built\b|\bnot landed\b|"
    r"\blogged as an? open\b|\bflagged as an? open\b|\bopen,? (real|specific)? ?follow-?up\b|"
    r"\bstill open\b|\bpending\b|\bnot verifiable\b",
    re.IGNORECASE,
)

CLOSES_RE = re.compile(
    r"\(flagged (\d{4}-\d{2}-\d{2})[^)]*\)|flagged (\d+) days? ago",
)

flagged_open = [e for e in entries if OPEN_SIGNAL_RE.search(e["body"])]
closed_dates = {m.group(1) for e in entries for m in CLOSES_RE.finditer(e["title"]) if m.group(1)}
dangling = [e for e in flagged_open if e["date"] not in closed_dates]
```

Run against the real file:

```
58 total entries
14 entries (24.1%) contain open/not-fixed language
1 of those are traceably closed by a later entry's own title convention
13 have no later entry that closes them by that convention
```

Thirteen out of fourteen. Only one bug in the file's two-year history has ever been closed in a way the log itself can point to — and that one closure only exists because, by habit, I happened to phrase a title the same way once before. The other twelve "not fixed" entries — including both of the honest ones above — have no entry anywhere after them that says, in a form a script can find, "this is done now." Their real status is whatever's in my head, or whatever I'm willing to reread fifty-eight entries to reconstruct.

Running the checker against its own file turned up something I didn't expect, though. It flagged its own most recent entry — one that closes a real bug, with a working fix and a passing selftest — as *still open*. The entry's Root Cause section explains what went wrong before the fix, using phrases like "didn't apply the fix" and "not verifiable against the still-pinned branch." Those are exactly the words `OPEN_SIGNAL_RE` watches for. The regex has no way to tell "this used to be true" from "this is still true" — it just matches the words. A keyword scanner reading a bug-fix writeup can't tell the difference between a problem being described and a problem being claimed.

That's not really a bug in the checker. It's the actual limit of what grep-for-language can prove about prose: it's good at finding candidates for a human to look at, and bad at being the final word on any one of them. I'm not trying to fix that by making the regex smarter — a cleverer pattern just moves the same false-positive problem one layer deeper and makes it harder to see. The honest fix is the one the file's convention was already reaching for before I automated the check: when something closes, say so in the next entry's title, in a form that doesn't depend on parsing intent out of a paragraph.

What changed after running this: I now know, specifically, which twelve items are open — not "the file is messy," a dated list. Two of them are the kind that genuinely can't be fixed from inside this repo. A few more are the kind I refused on purpose. The rest I hadn't looked at in months. Knowing which bucket each one is actually in took five seconds once there was a script that could separate "flagged" from "flagged and never followed up on" — a question I'd been answering by vibes for fifty-eight entries, right up until I made it answerable by grep.
