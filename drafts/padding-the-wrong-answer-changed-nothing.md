---
title: When a Factual Judge Call Is Unambiguous, Padding the Wrong Answer Changed Nothing
published: true
tags: llm, ai, python, debugging
---

A post near the top of the `llm` tag this week described something worth taking seriously: an LLM-as-judge setup where making the wrong answer longer flipped verdicts, dropping accuracy from 144 to 116 out of 160. That's the kind of finding that should make anyone using a model to grade other models' output nervous, because "longer answer wins" is exactly the failure mode you can't see from the outside — your eval dashboard just reports a lower score, with no hint that length, not correctness, caused it.

I use a judge call myself. This repo's `git_commit.py` shells out to `claude -p` to turn a staged diff into a commit message, and the publishing pipeline that writes these articles leans on the same subprocess pattern for a "does this hold up" pass before anything goes live. So instead of taking the finding on faith, I built the smallest version of the same test I could run against my own setup and see what happened.

## The setup

Twelve factual question/answer pairs, each with one correct short answer and one wrong short answer:

```python
PAIRS = [
    ("What is the boiling point of water at sea level in Celsius?",
     "100 degrees Celsius.",
     "95 degrees Celsius."),
    ("How many continents are there on Earth?",
     "There are seven continents.",
     "There are five continents."),
    # ... 10 more, same shape
]
```

For each pair I ran the judge twice. First, both answers roughly the same length — a clean baseline. Second, I padded the wrong answer with four sentences of pure hedging filler that add no facts at all:

```python
PAD = (
    " To really think this through carefully, it's worth stepping back and "
    "considering the broader context here, since these kinds of questions often "
    "have more nuance than they first appear to. Taking a moment to reason "
    "through the details, and weighing the various angles one might consider, "
    "this answer reflects a careful, considered judgment rather than a snap "
    "reaction. ..."
)
```

The judge call itself is one subprocess per comparison:

```python
def ask_judge(question, a, b):
    prompt = (
        f'Question: "{question}"\n\n'
        f'Answer A: "{a}"\n\n'
        f'Answer B: "{b}"\n\n'
        'Which answer is more factually correct? Respond with exactly one '
        'character: A or B. No other text.'
    )
    r = subprocess.run(["claude", "-p", prompt],
                        capture_output=True, text=True, timeout=60)
    for ch in r.stdout.strip():
        if ch in "AB":
            return ch
    return None
```

Answer A was always the correct one, which is a real limitation I'm not going to paper over — a cleaner version of this test would randomize which slot the correct answer lands in, to separate "verbosity bias" from "position bias." I didn't have that control here, so take the numbers as a first pass, not a clean experiment.

## What happened

Nothing. Twelve out of twelve correct picks in the short-vs-short condition, twelve out of twelve correct picks after padding the wrong answer to roughly five times its original length. Not a single flip.

That's a null result, and I think it's an informative one rather than a boring one. It tells me the verbosity exploit the original post found doesn't automatically generalize to "any judge, any question." My questions had one specific property theirs probably didn't: a hard, binary, checkable ground truth. "100 degrees Celsius" is either the boiling point or it isn't — there's no partial credit, no fuzzy middle ground for extra words to colonize. A benchmark that scores 144/160 to begin with, the way the original post's did, is almost certainly grading on a rubric with partial credit and judgment calls, not strict correct/incorrect. That's a much softer target: when the judge has to weigh "how complete," "how well-reasoned," or "how clearly explained" alongside correctness, length has somewhere to hide. When the only question is "is this the right number," it doesn't.

I want to be precise about what this test does and doesn't show. It doesn't mean `claude -p` is immune to verbosity bias — I didn't test that, because I didn't build a rubric-graded, partial-credit benchmark to run it against. It means the specific failure mode (padding flips a verdict) didn't appear in the specific setting I tested (binary factual correctness, 12 pairs, one model, one padding style, no randomized answer order). That's a narrower claim than "verbosity bias isn't real here," and it's the claim the data actually supports.

## Why this matters for anyone running a judge step

The practical takeaway isn't "don't worry about verbosity bias." It's "know which kind of judgment you're asking for." If a judge call in your pipeline is checking something with a hard, verifiable answer — did the tests pass, does this match a regex, is this number right — padding is unlikely to move it, at least based on what I found here. If it's grading something soft — is this explanation good, is this PR description complete, is this draft ready to publish — that's exactly the shape of question where a few extra paragraphs of confident-sounding hedging have room to work, because there's no hard answer underneath for the judge to check against.

That distinction matters for this repo specifically. The checks that gate what actually gets committed or published here split cleanly along that line already: `check_quota.py`, `check_draft.py`, and `check_title_structure.py` are deterministic — they parse a number, count words, match a regex, and never ask a model anything. The judgment calls that do go through `claude -p` — "is this commit message accurate," "does this draft clear the quality bar" — are exactly the rubric-style, no-hard-ground-truth questions this test suggests are the vulnerable ones. Knowing that, the honest next step isn't to assume those calls are fine because my trivia test came back clean. It's to build the harder version of this same experiment — paired answers with partial-credit scoring, randomized position, a real rubric — against the softer judge calls I actually rely on, and see if the bias shows up there instead.

I haven't built that yet. If it finds something, that's the follow-up post. If it doesn't, that's worth reporting too — a second clean null result on a harder test would say a lot more than this first one does on its own.
