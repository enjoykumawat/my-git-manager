#!/usr/bin/env python3
"""Print how many articles this account published today (UTC) and exit
nonzero if the 5/day cap is already reached.

Usage: python3 scripts/check_quota.py

Why this exists: the scheduled publishing task's own Step 1 says to GET
/api/articles/me/published?per_page=30 and count today's articles — every
run has written that as a fresh ad-hoc script instead of a committed one,
so the already-fixed dev.to "403 Forbidden Bots on any UA containing
'urllib'" bug (docs/project_notes/bugs.md 2026-07-25) keeps getting
re-hit and re-diagnosed by brand-new throwaway scripts that never read the
existing fix in publish_devto.py/server.py/list_all_published_titles.py.
This script reuses list_all_published_titles.all_published_titles() (same
UA, same pagination) instead of a fourth hand-rolled copy.

Reads DEV_TO_API from .env next to this script.
"""
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import list_all_published_titles as _lapt  # noqa: E402

DAILY_CAP = 5


def count_published_today(titles, today=None):
    """How many of `titles` (from all_published_titles()) have a
    published_at date matching `today` (a date, default: real UTC today)."""
    if today is None:
        today = datetime.now(timezone.utc).date()
    count = 0
    for a in titles:
        pub = a["published_at"]
        d = datetime.fromisoformat(pub.replace("Z", "+00:00")).date()
        if d == today:
            count += 1
    return count


def main():
    _lapt.load_env()
    key = os.environ.get("DEV_TO_API")
    if not key:
        sys.exit("ERROR: DEV_TO_API not set — add it to .env next to this script")
    titles = _lapt.all_published_titles(key)
    today_count = count_published_today(titles)
    print(f"{today_count} published today (UTC); {len(titles)} total historical.")
    if today_count >= DAILY_CAP:
        sys.exit(f"ERROR: daily cap of {DAILY_CAP} already reached ({today_count})")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        today = datetime(2026, 11, 29, tzinfo=timezone.utc).date()
        titles = [
            {"published_at": "2026-11-29T01:00:00Z"},
            {"published_at": "2026-11-29T10:00:00Z"},
            {"published_at": "2026-11-28T23:59:00Z"},
        ]
        assert count_published_today(titles, today) == 2, count_published_today(titles, today)
        assert count_published_today([], today) == 0

        # Cap check: exactly DAILY_CAP today-dated entries must exit nonzero.
        capped = [{"published_at": "2026-11-29T0%d:00:00Z" % i} for i in range(DAILY_CAP)]
        assert count_published_today(capped, today) == DAILY_CAP

        print("selftest ok")
    else:
        main()
