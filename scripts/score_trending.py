#!/usr/bin/env python3
"""Fetch trending dev.to posts across this account's watched tags, drop
this account's own posts, and score the rest by reactions + 3*comments —
the same arithmetic Step 2 of the scheduled publishing task runs by hand
(in-context, inside the model doing the run) every single time it fires.

Why this exists: unlike the daily-quota count (scripts/check_quota.py) and
this account's own per-tag score (scripts/score_published.py), the
trending-candidate fetch+dedupe+score step never got its own script. It's
pure HTTP + arithmetic + a username comparison — nothing in it needs a
model's judgment — but it kept getting redone live inside the LLM's own
context on every run instead of being extracted once, the same shape of
gap check_quota.py closed for the quota count in 2026-11-29 (see
docs/project_notes/bugs.md and key_facts.md). See
docs/project_notes/issues.md 2026-11-30 (second run).

Usage: python3 scripts/score_trending.py [tag ...]
  (defaults to ai llm mcp claudecode agents productivity)
Reads DEV_TO_API from .env next to this script (or the environment).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import list_all_published_titles as _lapt  # noqa: E402

ME = "enjoy_kumawat"
DEFAULT_TAGS = ("ai", "llm", "mcp", "claudecode", "agents", "productivity")


def fetch_tag(tag, key, top=7, per_page=20, max_429_retries=3, retry_delay=35):
    """Same rapid-sequential-requests-trip-the-rate-limit shape as
    devto_fetch.walk_published (docs/project_notes/issues.md 2026-12-10):
    6 tags fetched back to back with no delay 429s reliably. Retry a 429
    in place instead of raising."""
    req = urllib.request.Request(
        f"https://dev.to/api/articles?tag={tag}&top={top}&per_page={per_page}"
    )
    req.add_header("api-key", key)
    req.add_header("User-Agent", "Mozilla/5.0")
    attempt = 0
    while True:
        try:
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < max_429_retries:
                attempt += 1
                time.sleep(retry_delay)
                continue
            raise RuntimeError(f"dev.to API error {e.code}: {e.read().decode()[:400]}") from e


def score(post):
    return post.get("positive_reactions_count", 0) + 3 * post.get("comments_count", 0)


def dedupe_and_score(posts_by_tag, me=ME):
    """posts_by_tag: list of lists of raw dev.to article dicts.
    Returns a list of (score, title, tags, username, url) sorted descending,
    with every post whose author is `me` dropped before scoring."""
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


def main():
    _lapt.load_env()
    key = os.environ.get("DEV_TO_API")
    if not key:
        sys.exit("ERROR: DEV_TO_API not set — add it to .env next to this script")
    tags = sys.argv[1:] or DEFAULT_TAGS
    posts_by_tag = []
    for i, t in enumerate(tags):
        if i:
            time.sleep(1)
        posts_by_tag.append(fetch_tag(t, key))
    ranked = dedupe_and_score(posts_by_tag)
    print(f"{len(ranked)} deduplicated, self-excluded candidates across {len(tags)} tags.")
    for s, title, tag_list, username, url in ranked[:20]:
        print(f"{s:5d}  {title}  [{','.join(tag_list)}]  @{username}")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        fake_a = {"id": 1, "title": "A", "tag_list": ["ai"], "user": {"username": "other"},
                  "positive_reactions_count": 10, "comments_count": 2, "url": "u1"}
        fake_b = {"id": 2, "title": "B", "tag_list": ["llm"], "user": {"username": ME},
                  "positive_reactions_count": 999, "comments_count": 999, "url": "u2"}
        fake_c = dict(fake_a)  # same id as A, appears under a second tag
        ranked = dedupe_and_score([[fake_a, fake_b], [fake_c]])
        # B (self-authored) must be dropped regardless of score.
        assert len(ranked) == 1, ranked
        # A/C share an id — must be counted once, not twice.
        assert ranked[0][1] == "A"
        # reactions + 3*comments = 10 + 3*2 = 16
        assert ranked[0][0] == 16, ranked[0][0]
        print("selftest ok")
    else:
        main()
