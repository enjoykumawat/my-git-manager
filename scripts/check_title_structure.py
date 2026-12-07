#!/usr/bin/env python3
"""Classify published DEV.to titles by grammatical shape and flag overlap.

Why this exists: hard rule 2 of the scheduled publishing task says each new
title must use a different structure from the last 10 published titles. In
practice this has been done by hand every run: pull the last 10 titles,
describe each one's shape in prose, then argue the new title doesn't match
any of them. That's exactly the kind of judgment call that's cheap to get
wrong and expensive to audit after the fact — "a prepositional-phrase-lead
declarative" and "a possessive-subject declarative" are different enough to
write down as distinct, similar enough that two people (or the same model on
two different days) could disagree on whether a given title is one or the
other. It also only ever checks the last 10 — a shape can recur at title
#11, #25, #60 without the check ever seeing it, because nothing before this
script has looked at the full history. Flagged as an open gap (a standalone
title-structure-overlap script was "proposed but not shipped") in
docs/project_notes/issues.md 2026-12-03's log entry, never built until now.

This script doesn't replace human judgment about whether two titles *read*
differently — language is too flexible for a shape classifier to be the
final word. What it replaces is the "did this shape already happen in the
last 10" question, where a cheap, deterministic, auditable answer is exactly
what a repeating process needs, and "does this shape appear ANYWHERE in the
full history" is a question the manual process has never even tried to
answer, because doing it by hand across 240+ titles isn't realistic every
run.

Usage:
    python3 scripts/check_title_structure.py "A candidate title here"
    python3 scripts/check_title_structure.py --report   # classify the full history
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devto_fetch

# Order matters: more specific patterns are checked first, since a title can
# technically match more than one (a question that also starts with a
# numeral, say). The banned two-sentence reversal shape is checked first of
# all, because it's the one the owner's 2026-11-04 decision explicitly
# prohibits outright, not just asks to vary.
_RULES = [
    ("two_sentence_reversal", re.compile(
        r'[.!?]\s+It\b', re.IGNORECASE)),
    ("quoted", re.compile(r'^["“]')),
    ("question", re.compile(r'\?\s*$')),
    ("colon_subtitle", re.compile(r'^[^:]{5,70}:\s+\S')),
    ("numeral_lead", re.compile(r'^(\d+|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Zero)\b', re.IGNORECASE)),
    ("conditional_if", re.compile(r'^If\b', re.IGNORECASE)),
    ("conditional_when", re.compile(r'^When\b', re.IGNORECASE)),
    ("question_lead_does", re.compile(r'^(Does|Do|Can|Is|Are|Should|Would|How|What|Why)\b', re.IGNORECASE)),
    ("comparison_between", re.compile(r'\bBetween\b.{0,60}\band\b', re.IGNORECASE)),
    ("gerund_lead", re.compile(r'^\w+ing\b', re.IGNORECASE)),
    ("negation_lead", re.compile(r'^(No|Not|Nothing|Never)\b', re.IGNORECASE)),
    ("possessive_lead", re.compile(r"^(My|Our|This Repo's|This Project's)\b", re.IGNORECASE)),
    ("and_compound", re.compile(r'^\w[^.!?]*,?\s+and\s+\w[^.!?]*$', re.IGNORECASE)),
]


def classify(title):
    """Return the first matching shape name, or 'plain_declarative'."""
    title = title.strip()
    for name, pattern in _RULES:
        if pattern.search(title):
            return name
    return "plain_declarative"


def load_env(path=None):
    if path is None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass


def check_candidate(candidate, titles, window=10):
    """Return (shape, in_last_window, in_full_history, full_history_count)."""
    shape = classify(candidate)
    shapes = [classify(t) for t in titles]
    last_window = shapes[:window]
    return {
        "shape": shape,
        "in_last_window": shape in last_window,
        "in_full_history": shape in shapes,
        "full_history_count": shapes.count(shape),
        "total_titles": len(shapes),
    }


def main(argv):
    if "--selftest" in argv:
        _selftest()
        return
    load_env()
    key = os.environ.get("DEV_TO_API")
    if not key:
        sys.exit("ERROR: DEV_TO_API not set")
    titles = [a["title"] for a in devto_fetch.walk_published(key)]
    if "--report" in argv:
        from collections import Counter
        counts = Counter(classify(t) for t in titles)
        for shape, n in counts.most_common():
            print(f"{n:4d}  {shape}")
        print(f"{len(titles):4d}  TOTAL")
        return
    candidate = " ".join(a for a in argv if not a.startswith("--"))
    if not candidate:
        sys.exit(__doc__)
    result = check_candidate(candidate, titles)
    print(json.dumps(result, indent=2))
    if result["in_last_window"]:
        print("WARNING: shape repeats within the last 10 titles (hard rule 2 violation)")
    elif result["in_full_history"]:
        print(f"NOTE: shape '{result['shape']}' already used {result['full_history_count']} "
              "time(s) in full history, but not in the last 10 — allowed under hard rule 2 "
              "as written, flagged here since the rule only checks the last 10")


def _selftest():
    # The banned shape itself: "My X Did Y. It Never Z." — two sentences,
    # second one opening with "It".
    assert classify(
        "My Confirm Gate for Overwriting a Live Article Checked That I Meant It. "
        "It Never Checked Whether What I Approved Was Still There."
    ) == "two_sentence_reversal"
    assert classify('"No One Reviews What I Publish Except the Agent That Wrote It"') == "quoted"
    assert classify("Does My Comment-Reply Pipeline Know the Difference?") == "question"
    assert classify("Permission Theater: What My Docstrings Promise") == "colon_subtitle"
    assert classify("46 Trials Later, Tool Order Only Wins When Every Other Signal Is Gone") == "numeral_lead"
    assert classify("If Honesty Is the Trust Metric Instead of Zero Regressions, My Own Log Scores 3 Out of 175") \
        == "conditional_if"  # "3 Out of 175" doesn't lead the sentence, "If" does
    assert classify("A Read-Only Tool Can Be Wrong for Months Before Anyone Notices") == "plain_declarative"
    assert classify("Richer Docstrings Didn't Change Which Tool My Agent Picked") == "plain_declarative"

    # Window logic: a shape in position 11+ is in full history but not the
    # last-10 window.
    fake_titles = [f"Plain declarative sentence {i}." for i in range(10)] + \
        ["Does this repeat position 11?"] + ["Does this repeat too?"]
    result = check_candidate("Does a new question repeat?", fake_titles, window=10)
    assert result["shape"] == "question"
    assert result["in_last_window"] is False, result
    assert result["in_full_history"] is True, result
    assert result["full_history_count"] == 2, result

    result2 = check_candidate("Another plain declarative sentence here", fake_titles, window=10)
    assert result2["in_last_window"] is True, result2

    print("selftest ok")


if __name__ == "__main__":
    main(sys.argv[1:])
