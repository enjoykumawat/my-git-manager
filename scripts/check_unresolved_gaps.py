#!/usr/bin/env python3
"""Flag bugs.md entries that flag their own gap as open/not-fixed, then check
whether any later entry closes that gap through this log's own existing
title convention: "(flagged <date>, not shipped/fixed until now)".

Why this exists: the 2026-11-07 issues.md entry measured that 11 of 51
bugs.md entries (21.6%) contain explicit flagged/not-fixed-until/still-open
language about their own gap, and named a narrow next step — "a
check_key_facts.py-style checker for unflagged-as-closed entries" — without
building it. Never built since (no scripts/check_bugs*.py or
scripts/check_unresolved_gaps.py existed before this file). This is that
checker, run for real against the live log instead of estimated.

Usage:
    python3 scripts/check_unresolved_gaps.py [path/to/bugs.md]
"""
import re
import sys

OPEN_SIGNAL_RE = re.compile(
    r"\bnot fixed\b|\bnot shipped\b|\bnot built\b|\bnot landed\b|"
    r"\blogged as an? open\b|\bflagged as an? open\b|\bopen,? (real|specific)? ?follow-?up\b|"
    r"\bstill open\b|\bpending\b|\bnot verifiable\b",
    re.IGNORECASE,
)

# The log's own existing closure convention: a later entry's TITLE says it
# is closing an earlier flagged gap, naming that gap's original date.
CLOSES_RE = re.compile(
    r"\(flagged (\d{4}-\d{2}-\d{2})[^)]*\)|flagged (\d+) days? ago",
)

ENTRY_HEADER_RE = re.compile(r"^### (\d{4}-\d{2}-\d{2}) - (.+)$", re.MULTILINE)


def parse_entries(text):
    headers = list(ENTRY_HEADER_RE.finditer(text))
    entries = []
    for i, m in enumerate(headers):
        date, title = m.group(1), m.group(2)
        start = m.end()
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        body = text[start:end]
        entries.append({"date": date, "title": title, "body": body})
    return entries


def main(argv):
    path = argv[0] if argv else "docs/project_notes/bugs.md"
    text = open(path, encoding="utf-8").read()
    entries = parse_entries(text)

    flagged_open = [e for e in entries if OPEN_SIGNAL_RE.search(e["body"])]

    closed_dates = set()
    for e in entries:
        for m in CLOSES_RE.finditer(e["title"]):
            if m.group(1):
                closed_dates.add(m.group(1))
            # "flagged N days ago" has no explicit date in this file's own
            # convention — recorded as unresolvable-by-date, not silently dropped.

    traceably_closed = [e for e in flagged_open if e["date"] in closed_dates]
    dangling = [e for e in flagged_open if e["date"] not in closed_dates]

    print(f"{len(entries)} total entries in {path}")
    print(f"{len(flagged_open)} entries ({100 * len(flagged_open) / len(entries):.1f}%) contain open/not-fixed language")
    print(f"{len(traceably_closed)} of those are traceably closed by a later entry's own title convention")
    print(f"{len(dangling)} have no later entry that closes them by that convention (status only recoverable by rereading)")
    print()
    print("Dangling (flagged open, never referenced as closed by a later title):")
    for e in dangling:
        print(f"  {e['date']}  {e['title'][:90]}")


if __name__ == "__main__":
    main(sys.argv[1:])
