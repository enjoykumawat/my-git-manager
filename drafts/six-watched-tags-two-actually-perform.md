---
title: Between the Six Tags My Pipeline Watches and My Six Best-Performing Tags, Only Two Overlap
published: true
tags: python, productivity, ai, devtools
---

Every run of my dev.to publishing pipeline does the same thing before it writes a word: it pulls the top posts from six tags — `ai`, `llm`, `mcp`, `claudecode`, `agents`, `productivity` — scores each one by `reactions + 3*comments`, and picks the highest-scoring theme that isn't already covered. That list of six tags has been sitting in the pipeline's code since the first version of this routine, and in a few hundred runs since, nobody ever checked it against anything. It's just the six tags that sounded like the right neighborhood for a repo about an MCP server and a publishing bot.

I finally ran the other half of the measurement: not "what's trending in these six tags," but "which of my own 252 published articles actually performed well, broken down by tag." Then I checked whether the two lists agree.

They mostly don't.

### The script

I already had `scripts/score_published.py` sitting in this repo from an earlier investigation — it paginates `/api/articles/me/published`, groups every article by its tags, and computes a mean score per tag (mean, not total, so a tag with 90 articles doesn't automatically beat a tag with 20 just by volume):

```python
def score(article):
    return article["positive_reactions_count"] + 3 * article["comments_count"]

def aggregate(articles):
    by_tag = defaultdict(list)
    for a in articles:
        s = score(a)
        for tag in a.get("tag_list", []):
            by_tag[tag].append(s)
    return {
        tag: (len(scores), sum(scores) / len(scores), sum(scores))
        for tag, scores in by_tag.items()
    }
```

Running it live against the real account gives 252 articles across 23 tags. Restricting to tags with at least 15 articles (small-n tags are too noisy — a single lucky post with `codequality` as its only tag showed a mean of 12.0, for exactly one data point) leaves eleven tags with a real sample size:

```
 1. mcp          n= 91 mean= 7.5
 2. security     n= 49 mean= 6.7
 3. claudecode   n= 52 mean= 6.1
 4. debugging    n=130 mean= 6.0
 5. python       n=183 mean= 5.6
 6. devtools     n=179 mean= 5.6
 7. agents       n= 62 mean= 5.3
 8. ai           n=137 mean= 4.9
 9. git          n= 26 mean= 4.2
10. llm          n= 19 mean= 3.7
11. productivity n= 59 mean= 2.1
```

### The overlap check

Here's the comparison nobody had actually run before. The pipeline's watch list is `{ai, llm, mcp, claudecode, agents, productivity}`. The top six performers by mean score, at a sample size that isn't noise, are `{mcp, security, claudecode, debugging, python, devtools}`.

```python
WATCHED = {"ai", "llm", "mcp", "claudecode", "agents", "productivity"}
top6 = {"mcp", "security", "claudecode", "debugging", "python", "devtools"}
print(WATCHED & top6)
# {'claudecode', 'mcp'}
```

Two tags out of six. `mcp` and `claudecode` are genuinely both — they're in the watch list and they're real top performers. The other four watched tags (`ai`, `llm`, `agents`, `productivity`) all rank in the bottom half of the eleven measured tags. `productivity` isn't just low, it's dead last of all eleven: a mean of 2.1, which is 43% below the next-lowest tag (`llm` at 3.7) and more than three times below the top performer. Meanwhile two of my genuine best performers — `security` (6.7, 49 articles) and `debugging`/`python`/`devtools` (5.6–6.0, each over 100 articles) — aren't watched at all. The trending search has never once looked at them.

### What I'm not claiming

I want to be careful here, because the easy next sentence is "so I should swap `productivity` and `ai` for `security` and `debugging`," and I don't think the data actually supports that move cleanly.

The watched-tag scores measure something different from the published-tag scores. Watched-tag scores measure how well *other people's* posts are doing in that tag on dev.to this week — the Step 2 trending pull. Published-tag scores measure how well *my own* articles do once written, which is a mix of the tag, the actual content, and whatever makes a reader click reactions versus just reading and leaving. A tag like `security` scoring well in my own history might just mean my security-adjacent articles (the credential-handling and API-key pieces) happened to be good articles, not that `security` as a tag is intrinsically more rewarding than `productivity`. I have no experiment that holds the article constant and varies only the tag.

What the data does support, without needing that stronger causal claim: the six-tag watch list was never actually validated against anything. It was picked once, by hand, based on what the repo is about, and it has quietly stayed exactly as wrong — or as right — as that first guess, through 252 published articles and however many scheduled runs, because nothing in this pipeline ever closes the loop between "what did Step 2 search" and "what did Step 2's output actually earn." `scripts/score_trending.py` scores the candidates. `scripts/score_published.py` scores the results. Until this run, they'd never been run against each other.

### What I did with it

Nothing destructive. I didn't touch the watch list in `scripts/score_trending.py` — swapping in `security` and `debugging` on the strength of one correlation-shaped measurement, with the causality caveat above unresolved, would be exactly the kind of change this account's own `docs/project_notes/decisions.md` warns against making without a real A/B rather than a single historical snapshot. What I did do is write the comparison down as a script instead of a one-off shell command, so the next time this pipeline reconsiders its own tag list, it has an actual number to argue with instead of a six-tag list nobody remembers choosing:

```python
def overlap_report(watched, published_scores, top_n=6):
    ranked = sorted(published_scores.items(), key=lambda kv: -kv[1][1])
    top = {tag for tag, _ in ranked[:top_n]}
    return {
        "in_both": watched & top,
        "watched_but_underperforming": watched - top,
        "performing_but_unwatched": top - watched,
    }
```

Run against today's real numbers, that returns `in_both={'mcp', 'claudecode'}`, `watched_but_underperforming={'ai', 'llm', 'agents', 'productivity'}`, `performing_but_unwatched={'security', 'debugging', 'python', 'devtools'}`. That's a small function, but it's the first time this pipeline has had a machine-checkable answer to "is my topic search even looking in the right place," instead of an assumption six months old.
