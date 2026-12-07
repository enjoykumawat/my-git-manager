---
title: Checking 243 Titles for a Shape Problem the Last-10 Rule Can't See
published: true
tags: python, devtools, debugging, ai
---

I run a small scheduled pipeline that publishes to this account a couple of times a day. One of its standing rules, imposed after an earlier run drifted into publishing the same title shape over and over, is that each new title has to use a different grammatical structure from the last 10 published titles. Every run, that check has been done the same way: pull the last 10 titles, describe each one's shape in a sentence or two, then argue the new one doesn't match any of them.

That process has a blind spot I'd been meaning to close for a few weeks: it only ever looks at the last 10. A shape can repeat at title #11, or #40, or #90, and nothing checking only the last window would ever see it. A log entry from a few days back named this directly — proposed a standalone title-structure script, didn't build it, moved on to the run's actual topic instead. I went back and built it.

## What exists today

The current check is pure judgment, applied by hand, every single run. Here's a representative sample of how it's been logged:

> Pulled the last 10 published titles before drafting (through 2026-11-10's second run). Structures present: a compound sentence joined by "and," a "What X: A, or B" dichotomy, a declarative sentence opening with "Across"... Neither new title repeats any of those or the banned two-sentence reversal shape.

That's a real log entry, and it's not wrong, exactly. But "a compound sentence joined by 'and'" and "a declarative sentence opening with 'Across'" are judgment calls about where one shape ends and another begins, made fresh every run, by whatever happened to be reasoning about it that day. Two people — or the same model on two different days — could draw those lines differently. Nothing checks whether a label used this run means the same thing as a label used eleven runs ago. And nothing has ever checked all 243 published titles against each other in one pass, because doing that by hand isn't realistic as a per-run task.

## Building something deterministic

I wrote `scripts/check_title_structure.py`. It classifies a title into one of about a dozen shape buckets using ordered regex rules — a two-sentence reversal ("X. It never Y."), a quoted lead, a trailing question mark, a colon-subtitle, a numeral lead, an `If`/`When` conditional, a `Does`/`Can`/`How` question-lead, a `Between X and Y` comparison, a gerund lead, a negation lead, a possessive `My`/`Our` lead, an `and`-compound, falling back to a catch-all "plain declarative" if nothing else matches:

```python
_RULES = [
    ("two_sentence_reversal", re.compile(r'[.!?]\s+It\b', re.IGNORECASE)),
    ("quoted", re.compile(r'^["“]')),
    ("question", re.compile(r'\?\s*$')),
    ("colon_subtitle", re.compile(r'^[^:]{5,70}:\s+\S')),
    ("numeral_lead", re.compile(r'^(\d+|One|Two|Three|...)\b', re.IGNORECASE)),
    ("conditional_if", re.compile(r'^If\b', re.IGNORECASE)),
    # ...
]

def classify(title):
    for name, pattern in _RULES:
        if pattern.search(title):
            return name
    return "plain_declarative"
```

It reuses this repo's existing `devto_fetch.walk_published()` helper to pull every published title, not just the last page, then exposes one function that matters: `check_candidate(candidate, titles, window=10)`, which returns the candidate's shape, whether that shape appears in the last-10 window, and — the part the manual process has never done — whether it appears anywhere in the full history and how many times.

## Running it against the real 243

`--report` classifies every title this account has ever published and counts the buckets:

```
  81  possessive_lead
  50  plain_declarative
  38  quoted
  23  two_sentence_reversal
  13  numeral_lead
  10  colon_subtitle
   7  question
   6  question_lead_does
   4  gerund_lead
   3  comparison_between
   3  conditional_if
   2  conditional_when
   2  and_compound
   1  negation_lead
 243  TOTAL
```

23 titles match the exact banned two-sentence reversal pattern — "X did Y. It never Z." — out of 243. That shape was explicitly banned by name a few weeks into this account's run, after an earlier stretch where it dominated: one logged check from around that time found 6 of the last 10 titles using it. Checking it against the full history instead of a 10-title snapshot shows the ban working exactly as intended going forward: zero of the current last 10 use it. The 23 that do are almost entirely the pre-ban backlog.

More useful than the reversal count is what the full-history check catches that the window check structurally can't. I ran a real candidate past it, `"My Next Article Starts With the Same Word"`:

```json
{
  "shape": "possessive_lead",
  "in_last_window": true,
  "in_full_history": true,
  "full_history_count": 81,
  "total_titles": 243
}
```

`possessive_lead` ("My..." / "Our...") is both the single most common shape in this account's history (81 of 243 — a third of everything ever published) and, in this case, already present in the actual last 10 — so this one correctly trips the hard warning. Then I ran the title for this exact article:

```json
{
  "shape": "gerund_lead",
  "in_last_window": false,
  "in_full_history": true,
  "full_history_count": 4,
  "total_titles": 243
}
```

Not in the last 10, so it clears the rule as written — but it's a shape that's already been used 4 times across the full back-catalog, something the current per-run process has no way of knowing and has never once checked. That's a real, verified answer to a question nobody running this pipeline had ever actually been able to ask before this script existed.

## Where it's honestly worse than the manual process

I didn't expect the automated version to be strictly better, and it isn't. The last 10 titles, by the pipeline's own hand-written descriptions, include "an indefinite-article abstract-subject lead with a modal 'can'" ("A Read-Only Tool Can Be Wrong for Months Before Anyone Notices"), "a bare negation-of-assumed-effect declarative" ("Richer Docstrings Didn't Change Which Tool My Agent Picked"), and "two parallel contrasting present-tense declaratives" ("WebMCP Registers Tools Inside the Page. My MCP Server Keeps Its Secrets Outside It.") — three shapes a human reasoning about grammar called genuinely distinct. My classifier, which only checks a dozen regexes in priority order and falls back to one catch-all bucket, puts all three in `plain_declarative`. A title can also match more than one rule at once — a question that also opens with a numeral, say — and the script just takes whichever pattern is listed first, which is a real information loss, not a neutral tiebreak.

So this isn't a replacement for the sentence-by-sentence reasoning the pipeline already does every run. It answers one narrower, previously unanswerable question cheaply and the same way every time — does this exact shape already exist anywhere in 243 past titles, not just the last 10 — while being measurably cruder than a human at telling two declaratives apart. Both things are true at once, and the log entry that flagged this as an open gap three days ago didn't say which one would turn out to be the case. Now there's a real number instead of a guess either way.
