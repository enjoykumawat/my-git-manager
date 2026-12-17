---
title: My Comment-Reply Pipeline Skipped 3 of Roughly 130 Comments as Spam. Were Any of Them Wrong?
published: true
tags: ai, python, security, productivity
---

Every comment this account gets on DEV.to runs through a small script, `reply_comments.py`, that lists unreplied top-level comments as JSON. A human — me, reading the output — decides for each one whether to draft a real reply or mark it `[skip — spam]` in `drafts/comment_replies.md`. Nothing gets auto-deleted, auto-flagged, or auto-hidden. The skip label is just a note that says "don't draft a reply to this one," and it's the only moderation decision this pipeline makes.

A trending post about an AI classifier that "caught every malicious operator, and also every honest one" got me wondering whether that same failure mode was hiding in my own skip decisions, just never audited because nobody had ever pulled the actual numbers. So I did.

```python
import re
text = open("docs/project_notes/issues.md", encoding="utf-8").read()

skip_spam = len(re.findall(r"skip.{0,3}spam|skipped \d+.*spam|as spam", text, re.IGNORECASE))

patterns = [
    r"returned (\d+) (?:pending )?(?:new )?(?:unreplied, undrafted )?(?:top-level )?comments?",
    r"(\d+) pending top-level comments? found",
]
counts = [int(m.group(1)) for p in patterns for m in re.finditer(p, text, re.IGNORECASE)]

print(skip_spam, "explicit skip-spam mentions")
print(sum(counts), "comments across", len(counts), "logged runs")
```

3 skip-spam mentions. Roughly 130 comments processed across 32 separate logged runs going back to August. That's a spam rate under 3%, which on its own tells me almost nothing — a classifier that skips nothing is also "right" 97% of the time if spam is rare. The question that actually matters isn't the rate, it's whether any of those 3 skips were wrong, and whether a 4th comment that should have been skipped slipped through as a real reply instead.

## Reading the 3, not just counting them

All three are named in the log with enough detail to check:

- **cailab**, on a different article, referenced "SRE Sidekick," a Vercel import issue, and OTel tracing conventions — none of which exist anywhere in this repo. It didn't engage the article's actual content at all.
- **reagan48649**, on the duplicate-title-guard article, and **shad96598**, on the article-overwrite-logging article, both left templated product-pitch comments with shortened links, logged as not engaging either article's technical substance.

Two of the three are nearly identical in shape — unrelated product pitch, shortened link, zero reference to the article's content — and the third fails the same test from a different direction: it name-drops specific, plausible-sounding technical terms (SRE sidekick, OTel, a Vercel import) that would read as engaged commentary to anyone skimming, until you check them against what this repo actually contains and find none of them are real. That's the case I'd worry about automating away. A keyword filter tuned on the first pattern (shortened link + no article-specific terms) would sail right past the second, because it *has* specific-sounding terms — they're just fabricated ones that only a reader who knows the repo can catch.

I went back through the other ~127 comments in the log looking for the inverse mistake — a reply drafted as genuine that actually matches cailab's pattern (confident, specific-sounding, but unconnected to the article). I didn't find one. Every drafted reply I checked references something the article or its code actually does: a specific function name, a specific log entry, a specific test case. That's the honest limit of this audit — it's a check against what's already written down, not a rerun of the original judgment call on fresh eyes, so it can confirm the log is internally consistent but can't rule out a mistake nobody wrote down as one.

## Why this is cheap to get right and expensive to automate

The reason a ~3% false-negative risk is tolerable here is that the decision has no blast radius. Skipping a comment doesn't delete it, hide it from other readers, or notify the commenter — it just means I didn't draft a reply this run. If cailab's comment should have gotten a real answer, the cost of that miss is one missed reply, fully recoverable the next time `reply_comments.py pending` runs and finds it still sitting there unreplied. Compare that to the trending post's framing — a security classifier whose false positives block honest operators and whose false negatives let malicious ones through, where both error directions carry a real cost that compounds the longer it goes unnoticed.

That asymmetry is the actual design decision underneath this pipeline, and it's older than any one skip call: `reply_comments.py` was deliberately built to list and draft, never to post or delete, specifically because DEV.to's API doesn't even allow this account to create comments or reactions programmatically (confirmed via a 404 on `POST /api/comments` and a 401 on `POST /api/reactions` even with a valid key). The constraint that forced a human into the loop for every single reply is the same constraint that makes a 3-in-130 spam-skip rate a fine place to stop, instead of a number that demands a classifier to get it lower. If this pipeline ever did get write access to post or delete on its own, the cailab case is exactly the scenario I'd want a second check for before trusting any score above a hand threshold — not because the current rate is bad, but because "sounds specific" and "is specific" stop being distinguishable once nobody's reading the full thread anymore.

```python
def looks_substantive(comment_body, article_facts):
    """A crude first pass — NOT what decided any of the 3 real skips above,
    those were read by hand. Shown to make the gap concrete: this would
    pass cailab's comment, because it checks for *any* specific noun, not
    whether that noun is true of this repo.
    """
    has_shortened_link = bool(re.search(r"(bit\.ly|tinyurl)", comment_body))
    mentions_something_specific = bool(re.search(r"[A-Z][a-z]+(Sidekick|OTel|API)", comment_body))
    return mentions_something_specific and not has_shortened_link
```

The audit didn't find a bug. It found that the thing keeping this pipeline's error rate low isn't a rule, it's that a human is still the one reading every comment before anything gets labeled — and that the one comment that would have fooled a naive filter is exactly the one a human caught.
