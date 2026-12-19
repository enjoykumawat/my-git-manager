#!/usr/bin/env python3
"""Validate a drafts/<slug>.md file against the scheduled publishing task's
own stated Step 3 contract, before Step 4 calls publish_devto.py on it.

Checks:
  - frontmatter parses (reuses publish_devto.parse(), the same function the
    live publish path uses, so this checks what will actually be sent, not
    a second guess at it)
  - title present
  - tags: exactly 4
  - published: true
  - word count: 800-1500 (counted on the body only, after frontmatter is
    stripped, the same text dev.to would receive as body_markdown)
  - body does not start with a leading H1 (the title belongs in frontmatter
    only — publish_devto.parse() already promotes a leading "# " line into
    meta["title"] if no frontmatter title was given, so a body-leading H1
    either gets silently eaten as the title or, if a frontmatter title also
    exists, left sitting in the body as a duplicate heading)

Nothing in this pipeline ran these checks before this script existed: 3 of
202 real published article drafts in drafts/ were found under the 800-word
floor (772, 779, 795 words) the very first time this was run end to end.
See docs/project_notes/issues.md for the run that built this.

Usage:
    python scripts/check_draft.py drafts/<slug>.md    # single file, exit 1 on violation
    python scripts/check_draft.py --all                # audit every drafts/*.md, print a summary
    python scripts/check_draft.py --selftest
"""
import glob
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location(
    "publish_devto", os.path.join(ROOT, "publish_devto.py")
)
_publish_devto = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_publish_devto)
parse = _publish_devto.parse

WORD_MIN, WORD_MAX = 800, 1500
REQUIRED_TAGS = 4


def _raw_body_before_h1_promotion(text):
    """The body text exactly as split off frontmatter, before
    publish_devto.parse()'s own "promote a leading '# ' line into the
    title" step runs on it.

    parse() is the function that actually ships to dev.to, so check()
    below calls it directly for everything else. But that same promotion
    step means parse()'s *returned* body can never start with "# " by the
    time this script would see it — it's already been stripped out,
    regardless of whether a frontmatter title also existed. A check for
    "does the body start with a heading" written against parse()'s output
    is checking a string that was never going to fail. This helper
    re-does just the frontmatter split (not the H1 promotion) so the check
    below is actually looking at what the draft's author wrote.
    """
    if not text.lstrip().startswith("---"):
        return text
    parts = text.lstrip().split("---", 2)
    if len(parts) < 3:
        return text
    return parts[2].lstrip("\n")


def check(text):
    """Return a list of violation strings for one draft's raw text. Empty
    list means the draft satisfies every checked rule."""
    violations = []
    try:
        meta, body = parse(text)
    except ValueError as e:
        return [f"frontmatter: {e}"]

    if not meta.get("title"):
        violations.append("missing title")

    tags = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
    if len(tags) != REQUIRED_TAGS:
        violations.append(f"tags: expected {REQUIRED_TAGS}, got {len(tags)} ({tags})")

    if meta.get("published", "").lower() != "true":
        violations.append(f"published: expected 'true', got {meta.get('published')!r}")

    word_count = len(body.split())
    if not (WORD_MIN <= word_count <= WORD_MAX):
        violations.append(f"word count {word_count} outside {WORD_MIN}-{WORD_MAX}")

    if _raw_body_before_h1_promotion(text).lstrip().startswith("#"):
        violations.append("body starts with a leading '#' heading")

    return violations


def audit_all():
    total = 0
    clean = 0
    by_rule = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "drafts", "*.md"))):
        text = open(path, encoding="utf-8").read()
        # drafts/comment_replies.md is the comment-reply pipeline's own
        # output file, not an article draft — it has no frontmatter and
        # isn't a Step 3 product, so it's excluded here the same way Step 4
        # never calls publish_devto.py on it.
        if os.path.basename(path) == "comment_replies.md":
            continue
        total += 1
        violations = check(text)
        if not violations:
            clean += 1
        for v in violations:
            key = v.split(":")[0]
            by_rule.setdefault(key, []).append((os.path.basename(path), v))
    print(f"{clean}/{total} drafts pass all checks")
    for rule, hits in sorted(by_rule.items()):
        print(f"  {rule}: {len(hits)} violation(s)")
        for name, v in hits[:10]:
            print(f"    {name}: {v}")
    return by_rule


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        ok = (
            "---\n"
            "title: A Fine Title\n"
            "tags: ai, python, devtools, productivity\n"
            "published: true\n"
            "---\n" + ("word " * 900)
        )
        assert check(ok) == [], check(ok)

        too_short = ok.replace("word " * 900, "word " * 10)
        v = check(too_short)
        assert len(v) == 1 and "word count" in v[0], v

        wrong_tags = ok.replace("ai, python, devtools, productivity", "ai, python")
        v = check(wrong_tags)
        assert any("tags" in x for x in v), v

        leading_h1 = ok + "\n# Duplicate Heading\nmore text"
        v = check(leading_h1)
        assert not any("leading" in x for x in v), (
            "a heading after real body text isn't a *leading* H1",
            v,
        )

        actual_leading_h1 = (
            "---\n"
            "title: A Fine Title\n"
            "tags: ai, python, devtools, productivity\n"
            "published: true\n"
            "---\n"
            "# Duplicate Heading\n" + ("word " * 900)
        )
        v = check(actual_leading_h1)
        assert any("leading" in x for x in v), v

        unclosed = "---\ntitle: oops\n" + ("word " * 900)
        v = check(unclosed)
        assert len(v) == 1 and "frontmatter" in v[0], v

        not_published = ok.replace("published: true", "published: false")
        v = check(not_published)
        assert any("published" in x for x in v), v

        print("selftest ok")
    elif "--all" in sys.argv:
        audit_all()
    elif len(sys.argv) == 2:
        path = sys.argv[1]
        violations = check(open(path, encoding="utf-8").read())
        if violations:
            print(f"FAIL: {path}")
            for v in violations:
                print(f"  - {v}")
            sys.exit(1)
        print(f"OK: {path}")
    else:
        sys.exit(__doc__)
