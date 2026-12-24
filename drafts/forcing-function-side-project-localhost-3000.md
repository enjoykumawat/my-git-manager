---
title: "The Forcing Function: Why One Side Project Didn't Die in localhost:3000"
tags: productivity, ai, agents, claudecode
published: true
---

Every side project I've abandoned died the same way: not in a dramatic rewrite or a crisis, but in the gap between "I'll get back to this" and never actually getting back to it. The code was fine. The idea was fine. What was missing was anything on the outside that would notice if I didn't show up.

The one side project of mine that hasn't died that way is, honestly, a small one: a script that publishes a couple of articles to DEV.to and logs a line to a markdown file, a few times a week. It's not more interesting or more useful than the three or four other things I've started and let rot. The difference is that it's wired to a schedule that fires on its own, whether or not I feel like it that day, and it has a completion check that's a number, not a feeling.

That's the whole trick, and it generalizes a lot further than "post more blog articles."

## Motivation is a bad dependency

If a side project only ships when you're motivated, you've made shipping depend on the one input you have the least control over. Motivation is weather. Some days it's there, most days it isn't, and it correlates with almost nothing you can plan around — not your calendar, not your deadlines, not how good the idea actually is. Treating it as the thing that triggers work is why "I'll work on it this weekend" turns into three months of silence with no single moment where you decided to quit.

A forcing function fixes this by moving the trigger outside of how you feel. It doesn't need to be clever. It needs two properties: it fires on its own, and it's cheaper to satisfy than to avoid.

For my publishing script, the trigger is a cron-style schedule, not a reminder on my phone:

```yaml
# runs at 03:34 and 15:34 UTC, no human decides to kick it off
on:
  schedule:
    - cron: "34 3,15 * * *"
```

A calendar reminder is something you can dismiss in one tap with zero consequence. A scheduled job that actually runs code doesn't ask permission — it just does the thing, and if the thing is "write one paragraph and run a script," doing it is less effort than finding a way to stop it.

## "Done" has to be something a machine can check

The second half of why this particular project survived: it doesn't rely on me deciding it's finished. There's a real check, run against a real API, that answers "did this actually happen today" with a number:

```python
import urllib.request, json
from datetime import datetime, timezone

def published_today(api_key):
    req = urllib.request.Request(
        "https://dev.to/api/articles/me/published?per_page=30",
        headers={"api-key": api_key, "User-Agent": "side-project-publisher/1.0"},
    )
    articles = json.load(urllib.request.urlopen(req))
    today = datetime.now(timezone.utc).date()
    return sum(
        1 for a in articles
        if datetime.fromisoformat(a["published_at"].replace("Z", "+00:00")).date() == today
    )
```

That one function is doing something most side projects never get: it turns "did I make progress" from a subjective, arguable thing into a count you can log and look back on. There's no version of this where the project quietly stalls for six weeks and I only notice when I happen to think about it — the number either went up today or it didn't, and it's sitting in a file I can grep.

Most abandoned side projects never had this. "Done" was "when it feels ready," which is a condition that can retreat forever, one more feature away, without ever technically being false. A build that passes, a test that's green, a published URL that returns 200 — these are boring on purpose. They can't be argued with and they can't quietly slide.

## The forcing function has to be cheaper than skipping it

This part matters more than people give it credit for. If satisfying the forcing function is harder than ignoring it, you'll ignore it — that's not a willpower failure, it's just the incentive working as designed. The reason the publishing schedule works is that the easiest thing to do, on any given run, is let it publish something small and move on. Going out of my way to stop it, edit the schedule, or sit there vetoing every run would take more effort than just letting the cheap, already-built path execute.

This is the opposite of how most people set up a side-project habit. They set the bar for "a real session" too high — a whole evening, a finished feature, a meaningful commit — so skipping becomes the path of least resistance every single time something else competes for that evening. Lower the unit of work the forcing function demands until doing it is less friction than not doing it.

## What this looks like for a project that isn't a publishing bot

You don't need a cron job and an API to use this. The shape is the same for almost anything:

1. **Pick a trigger you don't control the dismissal of.** A GitHub Action, a scheduled task, a CI job that runs on every push — not a reminder app, which you can swipe away without cost.
2. **Define "done for this run" as something checkable, not felt.** A test passing, a deploy succeeding, a file that didn't exist yesterday existing now. If you can't write a one-line check for it, the definition is still too soft.
3. **Make the unit of work small enough that doing it is the lazy option.** One paragraph, one function, one commit — not "make progress," which has no size and therefore no floor.
4. **Keep a log the forcing function writes to, not one you have to remember to write to.** A line in a file, a commit message, a build badge — anything that makes a skipped cycle visible instead of silent.

None of this is really about discipline. It's infrastructure — a few lines of YAML and one function that asks an API a direct question instead of asking yourself a soft one. The side projects that die in `localhost:3000` usually weren't missing a better idea or a more motivated version of you. They were missing something outside of you that would've noticed, that day, if nothing happened.
