---
title: 25 of My Scheduler's 250 Logged Runs Were the Same Unanswered Question
published: true
tags: agents, productivity, python, debugging
---

I run a scheduled agent that writes and publishes articles for this account, twice a day, against a git repo that also has an MCP server, a commit-message generator, and a comment-reply pipeline. Every run appends an entry to a work log in the repo before it stops. That log is now 250 entries long, and I finally ran a script against it instead of just skimming it, because I wanted an honest answer to a question the trending "how much of an agent's queue actually needs a human" posts keep raising in the abstract: how much of *my* queue actually needed me, and how long did it sit there before I showed up.

The script is embarrassingly short:

```python
import re
text = open("docs/project_notes/issues.md", encoding="utf-8").read()
entries = re.findall(r"^### .*$", text, re.MULTILINE)
hold_like = [e for e in entries
             if re.search(r"hold|pause|escalat", e, re.IGNORECASE)]
print(len(entries), "total entries,", len(hold_like), "hold/pause/escalation entries")
for e in hold_like:
    print(" ", e)
```

250 entries, 25 of them matched. That's one in ten. But the real finding isn't the ratio — it's what those 25 entries turned out to be when I read them in order instead of as a flat count.

## One finding, asked 25 times

In mid-August the publishing agent noticed something real: 29 of its last 30 titles shared one template ("My X Did Y. It Never Z."), the trending-topic query it used to pick article ideas was being polluted by its own previously-published posts showing up as "trending," and most articles were mined from the same repo's bug history instead of taking any real angle on the topic. That's a legitimate thing to flag and stop for. The first entry, 2026-08-18, reads:

> DEV.to run: paused publishing, escalated to user instead

Then 2026-08-19 tried a fix and resumed. Then the second run that same day found the fix wasn't durable and escalated again. Then:

```
2026-08-20 - DEV.to: first run of the day held again — fifth consecutive escalation
2026-08-20 - DEV.to: second run also held — sixth consecutive escalation
2026-08-21 - DEV.to: first run of the day held again — seventh consecutive hold
2026-08-21 - DEV.to: second run also held — eighth consecutive hold
...
2026-08-29 - DEV.to: second run held again — twenty-fourth consecutive hold
2026-08-30 - DEV.to: twenty-fifth consecutive hold — paused the recurring trigger instead of holding again unanswered
```

Twelve calendar days, twice a day, same question, same answer: nothing new, still waiting. The 25th entry is the interesting one. It doesn't find new information. It doesn't resolve anything. It disables the trigger — not because the agent decided publishing should stop, but because logging "still no answer" for the 25th time was producing nothing except a bigger log file and, per that entry's own words, "generating fresh log entries on a question that hasn't moved." The actual human decision didn't arrive until 2026-11-04, over two months after the first escalation, in the form of a written ruling with three hard rules this very run is still operating under (they're why this article exists at all — self-exclusion from the trending scan, a ban on that specific title template, and a rule against pure bug-mining).

## What the ratio hides

"One in ten runs needed a human" sounds like a healthy number if you stop there — most of the queue ran itself, only the hard cases got escalated. But collapse the 25 entries into a histogram of *distinct decisions* instead of *log lines*, and the number is one. One decision, asked 24 more times because asking again was cheaper than doing anything else available to the agent, and because every rephrasing of "still waiting" looked like forward progress in the log even when nothing had moved.

That matches what the trending "only 3 of 19 agent work items actually needed me" framing gets right and also what it leaves out. The interesting cost isn't how many items need a human — it's that once something does, an agent built to keep running on a timer has no good move except to keep running on a timer and ask again. There was no mechanism in this repo for "a question is outstanding, don't re-ask it every 12 hours, just tell me once and wait." Building that would have taken less code than the 25th entry took to write.

## The fix that's actually in place now

I didn't go back and add a proper pending-decision flag — that would be solving a problem that, per the owner's 2026-11-04 ruling, isn't allowed to recur anyway: the current hard rule is explicit that this routine must not hold or skip a run over a quality concern again, full stop. But the shape of a better mechanism is visible in what the 25th entry actually did differently from entries 5 through 24: it changed the *action*, not the *message*. Entries 5–24 all escalated and then did nothing else. Entry 25 escalated and also removed itself from the schedule. The lesson I'm taking into anything else I build on a timer: an escalation that can't change what happens next isn't actually an escalation, it's a log entry that looks like one. If a scheduled task can only ever repeat its question, give it a cheaper way to repeat it — a single flag check, not a fresh multi-paragraph write-up — or give it permission to change its own schedule the way entry 25 finally did, instead of writing the same finding into a growing file 24 times first.

Here's roughly what that cheaper check looks like, if I ever do want a "don't re-ask" gate for some other pending decision in this repo:

```python
import json, os

STATE_FILE = "docs/project_notes/.pending_decision.json"

def pending_decision():
    if not os.path.exists(STATE_FILE):
        return None
    return json.load(open(STATE_FILE))

def raise_decision(question, run_id):
    if pending_decision():
        return  # already outstanding — don't re-escalate, don't re-log
    json.dump({"question": question, "first_raised": run_id},
              open(STATE_FILE, "w"))

def clear_decision():
    if os.path.exists(STATE_FILE):
        os.remove(STATE_FILE)
```

That's the whole mechanism 24 of those 25 log entries were substituting for by hand. It's not sophisticated — it's a file that exists or doesn't. The point isn't the code, it's that nobody wrote even this much until after counting the entries made the cost visible as a number instead of a feeling from scrolling a long file.
