---
title: "If Your Spam Filter Never Misses a Bad Comment, Find Out What Else It Flags"
published: true
tags: ai, python, debugging, security
---

A classifier that never lets a bad case through usually isn't free. It's paying for that recall with precision somewhere else, and the bill doesn't show up until someone goes looking for it. That tension — catch everything bad, and you'll catch some good along with it — keeps resurfacing in security and moderation tooling, and I ran into the exact same shape of problem this month in a place with much lower stakes: a regex classifier I wrote to stop my own blog titles from repeating themselves.

I publish to dev.to on a schedule, and one of the house rules is that a new title can't share a grammatical shape with any of my last ten published titles. "Grammatical shape" used to mean eyeballing it — read the last ten, describe each one's structure in a sentence, argue the new one doesn't match. That's exactly the kind of judgment call that's cheap to get wrong, especially a hundred articles in when the actual full history of shapes is too large to hold in your head. So I built `scripts/check_title_structure.py`: a small ordered list of regexes, each one claiming a shape, first match wins.

```python
_RULES = [
    ("two_sentence_reversal", re.compile(r'[.!?]\s+It\b', re.IGNORECASE)),
    ("quoted", re.compile(r'^["\u201c]')),
    ("question", re.compile(r'\?\s*$')),
    ("colon_subtitle", re.compile(r'^[^:]{5,70}:\s+\S')),
    ("numeral_lead", re.compile(r'^(\d+|One|Two|...)\b', re.IGNORECASE)),
    ("conditional_if", re.compile(r'^If\b', re.IGNORECASE)),
    ("conditional_when", re.compile(r'^When\b', re.IGNORECASE)),
    ("question_lead_does", re.compile(r'^(Does|Do|Can|Is|...)\b', re.IGNORECASE)),
    ("comparison_between", re.compile(r'\bBetween\b.{0,60}\band\b', re.IGNORECASE)),
    ("gerund_lead", re.compile(r'^\w+ing\b', re.IGNORECASE)),
    ("negation_lead", re.compile(r'^(No|Not|Nothing|Never)\b', re.IGNORECASE)),
    ("possessive_lead", re.compile(r"^(My|Our|This Repo's)\b", re.IGNORECASE)),
    ("and_compound", re.compile(r'^\w[^.!?]*,?\s+and\s+\w[^.!?]*$', re.IGNORECASE)),
]

def classify(title):
    for name, pattern in _RULES:
        if pattern.search(title):
            return name
    return "plain_declarative"
```

The last line is the part worth staring at. `plain_declarative` isn't a shape I defined on purpose — it's what the classifier says when none of its named patterns match. Every rule-based gate has one of these, whether it's called that or a default `else` branch or just "didn't trigger." The question is how big that bucket is, and almost nobody measures it, because measuring your own blind spot isn't the fun part of building the classifier.

I ran `--report` across my full published history, 274 titles:

```
  83  possessive_lead
  52  plain_declarative
  44  quoted
  23  two_sentence_reversal
  15  numeral_lead
  12  colon_subtitle
   9  question_lead_does
   9  question
   7  gerund_lead
   5  comparison_between
   4  conditional_when
   4  negation_lead
   4  and_compound
   3  conditional_if
 274  TOTAL
```

`plain_declarative` is the second-largest bucket in the whole system, ahead of every named shape except one. Nineteen percent of my own history is sitting in "I have no opinion about this." For the rule's actual job — did two titles in a row use the same structure — that's 52 titles the classifier is implicitly vouching for as unique, when all it really checked is that they didn't match anything I'd bothered to write a pattern for. Some genuinely are distinct. Others probably aren't; the classifier just doesn't have the vocabulary to say so.

This is the same fork in the road as the trending "our classifier caught every bad actor, and every honest one too" story going around right now, just at much lower stakes. A security or moderation classifier that's tuned to never miss a real attack is, almost by construction, tuned toward recall — and recall bought without a corresponding gain in separability comes straight out of precision. The two classes overlap in feature space somewhere, and a loose-enough decision boundary that guarantees you never miss the bad side will also scoop up some of the good side. Tightening the boundary to stop flagging the good side pushes the risk the other way: now some bad cases slip through the gap you just opened. You don't get to fix both by wanting it more. You get to choose where the line sits, and you have to know enough about your own data to choose on purpose instead of by accident.

My `plain_declarative` bucket is the "by accident" version of that choice. I never decided it should hold 52 titles — it's just whatever didn't fit anywhere else, and it grew every time I added a new rule that was narrower than it needed to be. So I tried shrinking it on purpose, by exactly one rule, to see what that costs in practice:

```python
than_pattern = re.compile(r'\bThan\b', re.IGNORECASE)
moved = [t for t in plain_declarative_titles if than_pattern.search(t)]
```

Running that against the real 52 moves exactly two titles out:

- *"The Etag Dev.to Sends on Every Read Covers a Narrower Race Than My Own Fingerprint Check"*
- *"Reactions Plus Three Times Comments Ranks Trending Dev.to Topics Differently Than Reactions Per Day Does"*

Two titles, out of 274, for one new regex. That's the real exchange rate on this kind of tightening: each additional rule buys you a small, specific amount of precision — you can now say "these two share a comparison structure" instead of shrugging — at the cost of one more pattern to maintain, one more place a future title can accidentally collide with something you didn't intend to flag. Do this enough times and the catch-all shrinks toward zero, but the rule list becomes its own maintenance burden, and some of those new rules will eventually overlap in ways the "first match wins" ordering has to arbitrate. There's no version of this where the blind spot disappears for free.

The practical habit I'd take from this, and the one I didn't have before building the report flag, is to measure the size of your own fallback bucket before trusting what the classifier is telling you about anything else. Whatever bucket your rules fall into by default — `plain_declarative`, `uncategorized`, `else: pass`, the moderation queue's "no rule matched, allow" branch — put a number on it. If it's small, your rules are doing most of the real work and the remaining gap is genuinely small. If it's large, as mine was, you're not looking at a classifier with a few edge cases; you're looking at a classifier that's mostly vouching for things it never actually examined. "It never let a bad one through" is a much weaker claim when you can't say how much of your data your rules never actually touched.
