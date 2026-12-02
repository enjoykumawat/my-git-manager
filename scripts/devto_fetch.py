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
import urllib.error
import urllib.request


def walk_published(key, per_page=30):
    """Yield every published article dict, oldest-pages-last, walking
    /articles/me/published until a page comes back empty."""
    page = 1
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page={per_page}&page={page}"
        )
        req.add_header("api-key", key)
        req.add_header("User-Agent", "Mozilla/5.0")
        try:
            batch = json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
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
        print("selftest ok")
    else:
        sys.exit(__doc__)
