#!/usr/bin/env python3
"""Shared page-walker for GET /articles/me/published.

Why this exists: by 2026-12-02 this exact loop — walk
/articles/me/published page by page until an empty batch comes back — had
been independently rewritten four times in this repo: publish_devto.py's
already_published(), server.py's _all_published_titles(), this directory's
own list_all_published_titles.py (all_published_titles()), and
score_published.py's all_published(), whose own docstring admits it was
retyped "the same way list_all_published_titles.py does" rather than
imported from it. None of the four copies share a cache, so a single
pipeline run that touches several of them refetches this account's entire
published history from scratch every time. See docs/project_notes/issues.md
2026-12-02 (second run).

This module is one canonical copy of the walk itself.
list_all_published_titles.py and score_published.py now call it instead of
re-looping. publish_devto.py and server.py are deliberately NOT migrated in
this change — they're the live publish path this same scheduled run
depends on minutes after this file is written, and swapping their
implementation out from under an in-flight publish is a bigger risk than
the duplication is worth fixing blind. Flagged here as an open gap for a
future run with room to test that path end to end before touching it.

Usage:
    import devto_fetch
    for article in devto_fetch.walk_published(key):
        ...
"""
import json
import time
import urllib.error
import urllib.request


def walk_published(key, per_page=30, max_429_retries=3, retry_delay=35):
    """Yield every published article dict, oldest-pages-last, walking
    /articles/me/published until a page comes back empty.

    Rapid back-to-back page requests (5+ pages for 140+ articles, no
    delay between them) trip dev.to's rate limit on their own, separately
    from the 429s the publish step already retries around. Retry a 429'd
    page request in place rather than raising, so a single multi-page walk
    doesn't fail outright. See docs/project_notes/issues.md 2026-12-10."""
    page = 1
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page={per_page}&page={page}"
        )
        req.add_header("api-key", key)
        req.add_header("User-Agent", "Mozilla/5.0")
        attempt = 0
        while True:
            try:
                batch = json.load(urllib.request.urlopen(req, timeout=30))
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < max_429_retries:
                    attempt += 1
                    time.sleep(retry_delay)
                    continue
                raise RuntimeError(f"dev.to API error {e.code}: {e.read().decode()[:400]}") from e
        if not batch:
            return
        yield from batch
        page += 1


if __name__ == "__main__":
    import sys

    if "--selftest" in sys.argv:
        import io

        calls = []
        pages = [
            [{"title": "a"}, {"title": "b"}],
            [{"title": "c"}],
            [],
        ]

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        def fake_urlopen(req, timeout=30):
            calls.append(req.full_url)
            return FakeResp(json.dumps(pages[len(calls) - 1]).encode())

        urllib.request.urlopen = fake_urlopen
        got = list(walk_published("fake-key", per_page=2))
        assert len(got) == 3, got
        assert got[-1]["title"] == "c", got
        assert len(calls) == 3, calls  # stopped only once a page came back empty

        # A 429 on one page retries in place instead of raising.
        calls.clear()
        attempts_left = {"n": 2}

        def fake_urlopen_429_then_ok(req, timeout=30):
            calls.append(req.full_url)
            if attempts_left["n"] > 0:
                attempts_left["n"] -= 1
                raise urllib.error.HTTPError(
                    req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"Retry later")
                )
            return FakeResp(json.dumps([]).encode())

        urllib.request.urlopen = fake_urlopen_429_then_ok
        real_sleep, time.sleep = time.sleep, lambda s: None
        try:
            got = list(walk_published("fake-key", per_page=2, retry_delay=0))
        finally:
            time.sleep = real_sleep
        assert got == [], got
        assert len(calls) == 3, calls  # 2 retries + the final success
        assert attempts_left["n"] == 0, attempts_left

        # A 429 that outlasts max_429_retries still raises.
        calls.clear()

        def fake_urlopen_always_429(req, timeout=30):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(
                req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"Retry later")
            )

        urllib.request.urlopen = fake_urlopen_always_429
        time.sleep = lambda s: None
        try:
            try:
                list(walk_published("fake-key", max_429_retries=2, retry_delay=0))
                raise AssertionError("expected RuntimeError")
            except RuntimeError as e:
                assert "429" in str(e), e
        finally:
            time.sleep = real_sleep
        assert len(calls) == 3, calls  # initial attempt + 2 retries, then raise

        print("selftest ok")
    else:
        sys.exit(__doc__)
