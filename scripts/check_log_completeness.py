#!/usr/bin/env python3
"""Compare the live DEV.to article count against what issues.md's own
run-header lines claim to have published.

Why this exists: every scheduled publishing run writes a "### <date> -
DEV.to: N article(s) published (...)" header into issues.md and treats that
file as the record of what happened. Nothing has ever checked that record
against the one source that can't be out of sync with itself: the DEV.to
API's own article count. Built 2026-12-27 after noticing the 2026-12-26
second run (the "judge call" article, published 12:42 UTC) has no header at
all in issues.md.

Usage:
    python3 scripts/check_log_completeness.py

Reads DEV_TO_API from .env next to this script (via devto_fetch's caller
pattern — load_env comes from check_title_structure, reused here).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import devto_fetch  # noqa: E402
from check_title_structure import load_env  # noqa: E402

ISSUES_MD = os.path.join(os.path.dirname(HERE), "docs", "project_notes", "issues.md")

HEADER_RE = re.compile(
    r'^### (\d{4}-\d{2}-\d{2}) - DEV\.to: (\d+) articles? published', re.MULTILINE
)


def claimed_total(text):
    """Sum of N across every '### <date> - DEV.to: N article(s) published'
    header, whatever the trailing parenthetical wording."""
    return sum(int(n) for _, n in HEADER_RE.findall(text))


def main():
    load_env()
    key = os.environ.get("DEV_TO_API")
    if not key:
        sys.exit("ERROR: DEV_TO_API not set")
    live_total = sum(1 for _ in devto_fetch.walk_published(key))
    with open(ISSUES_MD) as f:
        text = f.read()
    claimed = claimed_total(text)
    gap = live_total - claimed
    print(f"live published (DEV.to API): {live_total}")
    print(f"claimed across all run headers (issues.md): {claimed}")
    print(f"gap (live minus claimed): {gap}")
    if gap != 0:
        print(f"NOTE: {gap} live article(s) are not accounted for by any run header's claimed count.")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sample = (
            "### 2026-01-01 - DEV.to: 2 articles published (first run of the day)\n"
            "body text, not a header\n"
            "### 2026-01-02 - DEV.to: 1 article published (batch)\n"
            "### 2026-01-02 - DEV.to comment replies: 7 drafted\n"
        )
        assert claimed_total(sample) == 3, claimed_total(sample)
        print("selftest ok")
    else:
        main()
