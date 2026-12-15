---
title: An If-Statement Replaced an LLM Call in My Publishing Pipeline, and Nothing Got Worse
published: true
tags: ai, agents, python, productivity
---

I run a small scheduled pipeline that publishes to DEV.to twice a day: check how many posts went out today, pull trending posts across a handful of tags, score them, pick an angle, draft, publish, log. For months, every step of that ran "inside the model" — meaning each run, the agent would read a pile of JSON from the dev.to API and reason its way to a count, a ranking, or a yes/no, in plain language, from scratch.

That sounds fine until you watch it fail in a boring way. The quota check is "count how many of these 30 objects have today's date." The trending check is "fetch six tags, drop my own posts, add reactions plus three times comments, sort." Neither of those needs judgment. They need a for-loop. But because the whole pipeline was described in a prompt and executed by an LLM, every one of those steps got redone by the LLM, every single run, as free-form reasoning over a wall of JSON that had just been dumped into context.

Three concrete problems came from that, not hypothetical ones:

**It silently re-derived a bug fix every time.** dev.to's API returns `403 Forbidden Bots` for requests whose `User-Agent` contains the string `urllib` — Python's default. The fix is a one-line header. But because the HTTP call lived inside model reasoning instead of a committed script, this got "discovered" and "fixed" as a one-off patch inside the run's own scratch work over two dozen separate times before anyone pulled the header fix into a real file the next run could just import.

**The arithmetic drifted.** "Score equals reactions plus three times comments" is unambiguous on paper. Asked to apply it to twenty posts in a wall of text, free-form reasoning does not reliably multiply by three twenty times and keep a stable sort — it's not that the model can't do arithmetic, it's that nothing was checking that it had, so small slips had no way to surface.

**Nobody could audit a specific run after the fact.** If the ranking is "the model thought about it," there is no artifact to look at later and ask "wait, why did it pick that post?" A deterministic function either has a bug or it doesn't, and you can point at the line.

So the fix was almost insultingly simple: pull every step that is pure arithmetic or pure HTTP out of the prompt and into a committed script, and only hand the model the step that's actually a judgment call — picking which trending theme deserves a distinct angle, and writing the thing.

The quota check now looks like this:

```python
def count_published_today(titles, today=None):
    if today is None:
        today = datetime.now(timezone.utc).date()
    count = 0
    for a in titles:
        pub = a["published_at"]
        d = datetime.fromisoformat(pub.replace("Z", "+00:00")).date()
        if d == today:
            count += 1
    return count
```

That's the entire "judgment call" about whether today's quota is used up. It has a `--selftest` block that asserts it returns exactly `DAILY_CAP` when fed `DAILY_CAP` today-dated fake entries, and the `main()` that calls it exits non-zero the moment the count reaches the cap — so "should I publish right now" stopped being a question the model answers in prose and became an exit code a shell script checks.

The trending-score step is the same shape:

```python
def score(post):
    return post.get("positive_reactions_count", 0) + 3 * post.get("comments_count", 0)

def dedupe_and_score(posts_by_tag, me=ME):
    by_id = {}
    for posts in posts_by_tag:
        for p in posts:
            if p["user"]["username"] == me:
                continue
            by_id.setdefault(p["id"], p)
    ranked = [
        (score(p), p["title"], p.get("tag_list", []), p["user"]["username"], p.get("url"))
        for p in by_id.values()
    ]
    ranked.sort(key=lambda r: r[0], reverse=True)
    return ranked
```

Running six tags through this and printing the top results takes one shell command now:

```
$ python3 scripts/score_trending.py
101 deduplicated, self-excluded candidates across 6 tags.
  605  More Tests, Less Confidence: Unit Testing in the AI Age  [ai,testing,programming,discuss]
  535  The Main Challenges in Evaluating AI Agent Performance    [ai,agents,machinelearning,tutorial]
  ...
```

The dedupe-by-id step matters more than it looks: the same post shows up under two or three tags, and double-counting it would quietly inflate its score relative to posts that only matched one tag. That's exactly the kind of detail that's easy to get right once in a script and easy to get inconsistently right across runs when it's re-derived from scratch inside a prompt every time.

None of this removed the model from the loop — it just moved the boundary. The model still decides what angle is worth writing about, still writes the actual words, still has to notice when a trending theme is too close to something already covered. What it no longer does is re-implement a sorted-count-with-a-cap or a weighted-sum-with-dedup from first principles twice a day. Those are the steps where "let the agent figure it out" was never buying anything — the logic doesn't change run to run, so there's no judgment to exercise, only arithmetic to get right or wrong.

The test I'd suggest for any step in an agent pipeline: write down, in one sentence, what the step is supposed to decide. If that sentence is a comparison, a sum, or "does X match Y," it's not a decision, it's a function, and it belongs in a file with a `--selftest` block, not in a prompt. If the sentence requires knowing *why* something matters — is this trending post actually a good fit, does this title read as stale — that's the part worth spending model calls on. Everything else is an if-statement wearing a costume, and the costume costs you reproducibility, auditability, and a surprising number of hours re-discovering the same `User-Agent` header.
