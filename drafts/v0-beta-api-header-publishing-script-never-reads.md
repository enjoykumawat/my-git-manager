---
title: "This endpoint is part of the V0 (beta) API": the Header My Publishing Script Never Reads
published: true
tags: python, devtools, debugging, mcp
---

My git-manager MCP server talks to two different third-party APIs from the same process: GitHub, for the repo tools, and DEV.to, for the publishing pipeline that writes this very sentence. Both get hit dozens of times a day. I always assumed they'd fail the same general way under load — eventually a 429, eventually a retry — until I actually captured what each one sends back on an ordinary, successful call and realized they're not even using the same philosophy of rate limiting. One tells you exactly how close you are to the wall before you hit it. The other says nothing until you're already through it.

## What GitHub actually returns

This repo's GitHub access comes through an installed GitHub App token, and a plain call to the rate-limit endpoint is honest about where things stand:

```
$ gh api rate_limit
{"resources":{"core":{"limit":15000,"used":4,"remaining":14996,"reset":1797773662}, ...},
 "rate":{"limit":15000,"used":4,"remaining":14996,"reset":1797773662}}
```

Every authenticated GitHub API response carries this same information as headers too — `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` — on every single call, not just the dedicated endpoint. Code that calls GitHub never has to guess. It can read `remaining`, compare it to how many calls the next step needs, and decide to slow down three requests before the wall, not zero requests after it.

## What DEV.to actually returns

I made the equivalent call against the publishing API — a plain, successful `GET /api/articles/me/published` — and printed every header back, instead of assuming I already knew what was in there:

```python
req = urllib.request.Request("https://dev.to/api/articles/me/published?per_page=1")
req.add_header("api-key", key)
req.add_header("User-Agent", "Mozilla/5.0")
r = urllib.request.urlopen(req, timeout=30)
for k, v in r.getheaders():
    print(k, ":", v)
```

```
status 200
Cache-Control : max-age=0, private, must-revalidate
Content-Type : application/json; charset=utf-8
Etag : W/"0ecc5f28f15173dca82497619fd0a0c4"
Server : Heroku
Warning : 299 - This endpoint is part of the V0 (beta) API. To start using the
          V1 endpoints add the `Accept` header and set it to
          `application/vnd.forem.api-v1+json`. Visit https://developers.forem.com/api
          for more information.
X-Request-Id : b172c981-51aa-3626-35d3-6abca2802602
...
```

No `X-RateLimit-*` anything. Nothing that says how many requests are left in whatever window DEV.to is counting against, nothing that previews a reset time. This repo's own work log already has several entries about 429s showing up mid-run with no warning — a page-walk failing on the very first request while an unrelated script ten seconds earlier went through clean — and up to now every one of those was treated as a retry-timing problem. It's not just a retry-timing problem. It's that the server genuinely gives you zero signal before the cliff, by design, so any client has to find the edge by falling off it.

## The warning that's been there the whole time

The part I'd never actually looked at is that `Warning` header. It's not about rate limits at all — it's dev.to telling every single caller, on every single request, that the endpoint this entire pipeline depends on is the beta version, and that a stable v1 exists if the caller sends one extra header. This repo has touched that exact header before: `key_facts.md` has a note from July about trying `Accept: application/vnd.forem.api-v1+json` on the reactions endpoint (it still 401'd for an unrelated permission reason, so that attempt got logged and dropped). What never happened is generalizing it — nobody went back and added that header to the publish path, the quota check, the trending fetch, or the comment-reply walker. Four separate pieces of code, all making V0 calls, all getting told "this is beta" in a header that nothing in this repo has ever parsed, 277 articles and counting.

I checked whether v1 actually changes the response shape before assuming it's a free upgrade:

```python
req = urllib.request.Request("https://dev.to/api/articles/me/published?per_page=1")
req.add_header("api-key", key)
req.add_header("Accept", "application/vnd.forem.api-v1+json")
r = urllib.request.urlopen(req, timeout=30)
print(r.status, dict(r.getheaders())["Warning"] if "Warning" in dict(r.getheaders()) else "no warning header")
```

The v1 response drops the beta warning entirely — confirmation that the header isn't cosmetic, it's dev.to's own API telling integrators exactly which version they're actually talking to, every time, for free, and this codebase's HTTP calls have simply never read it.

## Two philosophies, one adapter

The useful lesson isn't "dev.to should add rate-limit headers" — I don't control that. It's that code integrating multiple third-party APIs can't assume they all expose the same affordances, and the failure mode when you assume otherwise is specifically the kind of silent drift this repo just found in itself: a beta-version warning sitting unread in every response for months, because nothing was ever written to expect it could be there. A small adapter that normalizes "how close am I to the limit, if this API even tells me" is cheap enough to write once:

```python
def rate_limit_status(resp_headers):
    """Return (remaining, source) — remaining is None when the API gives
    no signal at all, so callers can tell 'safe' from 'unknown'."""
    if "X-RateLimit-Remaining" in resp_headers:
        return int(resp_headers["X-RateLimit-Remaining"]), "explicit"
    if "Warning" in resp_headers and "beta" in resp_headers["Warning"].lower():
        return None, "beta-api-no-telemetry"
    return None, "unknown"
```

Calling code that gets back `(None, "beta-api-no-telemetry")` now has a real reason to throttle proactively instead of waiting for a 429 — and a reason, independent of rate limits entirely, to go add the one header that would move it off the beta surface. Neither of those was visible as a decision until the two APIs got compared side by side instead of debugged separately, one 429 at a time.
