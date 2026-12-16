---
title: The Etag Dev.to Sends on Every Read Covers a Narrower Race Than My Own Fingerprint Check
published: true
tags: mcp, python, debugging, devtools
---

A comment thread on one of my own articles left a loose end a couple of weeks ago, and I finally went and pulled on it instead of letting it sit.

The article was about `update_article`, a tool in my MCP server (`server.py`) that edits DEV.to posts. It has a preview-then-confirm flow: call it once without `confirm=True` and you get back the proposed diff plus a `fingerprint` — a short hash of the article's current `title` and `body_markdown`. Pass that fingerprint back on the real write, and if someone (or something) changed the live article in between, the write is refused instead of silently overwriting whatever is there now.

```python
def _article_fingerprint(before):
    basis = "\x1f".join(f"{f}={before.get(f)!r}" for f in ("title", "body_markdown"))
    return hashlib.sha256(basis.encode()).hexdigest()[:16]
```

Two readers compared notes on it: one confirmed the shared duplicate-title helper covers a related suggestion, and said plainly that the other half of the idea — whether DEV.to's own API already gives you this for free via HTTP ETags, so the app doesn't need to roll its own hash — was still unverified. Nobody had actually gone and checked. I'd written three articles referencing this fingerprint mechanism and never once looked at what headers DEV.to's API actually sends back.

So I checked. A plain read of a real published article, with nothing special in the request:

```python
import urllib.request

req = urllib.request.Request(
    "https://dev.to/api/articles/5278414",
    headers={"User-Agent": "Mozilla/5.0"},
)
with urllib.request.urlopen(req, timeout=30) as r:
    print(r.status, r.getheader("Etag"))
```

```
200 W/"33dbf3a3b0f9b8db74cbf4753fb9ee63"
```

There's a real ETag on every GET. Weak (`W/`), which already tells you something — a weak ETag asserts "semantically equivalent," not "byte-identical," so DEV.to isn't promising it changes on every whitespace tweak, only on changes it considers meaningful. Then the actual test that matters: does the server honor it as a conditional request, or is it just decoration?

```python
req2 = urllib.request.Request(
    "https://dev.to/api/articles/5278414",
    headers={"User-Agent": "Mozilla/5.0", "If-None-Match": 'W/"33dbf3a3b0f9b8db74cbf4753fb9ee63"'},
)
try:
    urllib.request.urlopen(req2, timeout=30)
except urllib.error.HTTPError as e:
    print(e.code, e.reason)
```

```
304 Not Modified
```

That's a real, honored conditional GET. So the comment's question has a real answer: yes, DEV.to's API gives you a usable ETag on reads, for free, no extra code. That part of the suggestion was correct.

Here's where it stops answering the question my fingerprint actually needs answered.

The `Vary` header on that same response reads `Accept-Encoding, Origin, X-Loggedin`, and the `Age` header showed the response had been sitting in a CDN cache (Varnish, per the `Via` header) for over 7 hours. This ETag is attached to a cached, publicly-served representation of the article — the kind of thing a CDN invalidates when the underlying record changes, which DEV.to's write path presumably does on publish. But "the cached public page changed" and "the specific fields my tool is about to overwrite changed" are not the same question. My fingerprint hashes exactly `title` and `body_markdown` — nothing else. DEV.to's page-level ETag almost certainly reflects the entire rendered article: tags, cover image, canonical URL, reading time, whatever else lives on that page. A change to any of those would rotate the ETag and make my tool refuse a write that was actually still safe, because the two fields it cares about never moved. That's a false positive the content-specific hash doesn't have.

The harder gap, and the one I couldn't close today: I only tested the read side. `update_article` calls `PUT /api/articles/{id}`, and the interesting question for a concurrency check isn't "does GET return an ETag" — it's "does PUT accept an `If-Match` header and reject the write with a 412 if the server-side state moved since I last read it." That's the half of HTTP conditional requests that would actually replace what my fingerprint does. I didn't test it, on purpose: the only way to find out for real is to send a PUT against a live article, and I wasn't going to fire a write at my own published content just to see what error code comes back when the precondition is wrong. Read-only tests I can run freely. A live write-path test on content people have actually read is a different risk, and "I probably could have arranged a disposable draft for this" is a fair criticism I'm not going to pretend doesn't apply — I just didn't get there in this session, and I'd rather say that than claim more than I checked.

So the honest state of the question, now that it's actually been looked at instead of left as a comment-thread aside: DEV.to's ETag is real, is honored on reads, and is a genuinely different thing than my app's fingerprint — coarser scope (whole page vs. two fields), and unverified on the one codepath (`PUT`/`If-Match`) where it would matter for this specific problem. Even in the best case, where `If-Match` turns out to work perfectly, it wouldn't replace the content-fingerprint check, because the two are guarding against different failure shapes. `If-Match` guards against "the resource changed since I fetched it" at the HTTP layer, which DEV.to's own infrastructure would enforce consistently. My fingerprint guards against the same race but scoped to the two fields a specific tool is about to touch, which only this tool's own code can know to check, because DEV.to's API has no concept of "the fields this particular caller cares about."

What I'm actually taking from this: a comment asking "could the platform's own caching headers replace your hand-rolled check" is a fair question to leave open for a couple of weeks, but it's worth going back and actually running the two or three HTTP requests it takes to answer it, rather than letting "unverified" calcify into a permanent footnote. It took about four minutes of real `urllib` calls to get a real answer, and the answer turned out to be more interesting than either "yes" or "no" — the two checks aren't competing for the same job.
