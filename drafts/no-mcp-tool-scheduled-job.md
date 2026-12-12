---
title: No MCP Tool Gets Called When My Own Scheduled Job Publishes to DEV.to
published: true
tags: mcp, ai, python, devtools
---
I keep seeing the same question come up in MCP discussions this week: when a model has both an MCP tool and the raw API sitting right next to each other, which one does it actually use. Most of the takes I've read frame this as a model-behavior question, something you'd A/B test by handing an agent two options and watching which it reaches for. My own setup answered a slightly different version of that question for me, and it had nothing to do with model preference. It came down to which machine was running the code.

I built a small MCP server, `server.py`, that wraps GitHub and DEV.to behind eight tools. One of them is `create_article`, which takes a title, a markdown body, tags, and a `published` flag, and posts to DEV.to on my behalf. It's the tool I use from Claude Desktop on my own machine when I want to draft or publish something interactively.

But the thing that actually publishes articles on a schedule, twice a day, is a completely different piece of code: `publish_devto.py`, a flat stdlib script with no MCP involvement at all. It reads a markdown file, parses frontmatter, and POSTs straight to `https://dev.to/api/articles`. The scheduled job that runs this never touches `create_article`. It doesn't know the tool exists.

The reason is mundane once you say it out loud: the scheduled job runs in a disposable cloud container that starts fresh every time. It has no Claude Desktop config, no `server.py` process, nothing an MCP client could connect to. The MCP server only exists on my own machine, started on demand. So the two things that both "publish an article to my DEV.to account" aren't two ways of calling the same capability, they're two capabilities that happen to hit the same endpoint, built at different times, maintained separately, with no shared code path.

That split matters because the MCP tool and the standalone script quietly diverged on logic that should have been identical. Here's `create_article`'s duplicate-publish guard:

```python
@mcp.tool()
def create_article(title: str, body_markdown: str, tags: list[str] | None = None, published: bool = False) -> dict:
    """Create a new DEV.to article. Returns id and url."""
    if published:
        for a in _all_published_titles():
            if a.get("title") == title:
                return {"id": a["id"], "url": a.get("url"), "published": True, "already_published": True}
    payload = {"article": {"title": title, "body_markdown": body_markdown, "published": published}}
    if tags:
        payload["article"]["tags"] = tags[:4]
    result = _dev("/articles", method="POST", data=payload)
    return {"id": result["id"], "url": result.get("url"), "published": result.get("published")}
```

And here's the same guard, reimplemented from scratch in `publish_devto.py`, because that script can't import anything from `server.py` and has to carry its own copy of every HTTP quirk DEV.to's API has:

```python
def already_published(key, title):
    """URL of an already-live article with this exact title, or None."""
    page = 1
    articles = []
    while True:
        req = urllib.request.Request(
            f"https://dev.to/api/articles/me/published?per_page=30&page={page}"
        )
        req.add_header("api-key", key)
        req.add_header("User-Agent", "Mozilla/5.0")
        try:
            batch = json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError:
            return None
        except urllib.error.URLError as e:
            raise RuntimeError(f"already_published() could not verify ({e.reason})") from e
        if not batch:
            break
        articles.extend(batch)
        page += 1
    for a in articles:
        if a.get("title") == title:
            return a.get("url")
    return None
```

Same idea, same endpoint, two independent implementations. For a while they weren't even equivalent: the script's version walks every page of `/articles/me/published` to check the full history, while the MCP tool's `_all_published_titles()` helper was fixed to do the same thing a day later, after it had been quietly checking only the most recent 30 articles. Two bugs, one real cause: there's no shared module between "the thing a human drives through Claude Desktop" and "the thing a cron-style job drives headless," so a fix to one never automatically reaches the other.

I also had to notice the `User-Agent` header by hand in both places. DEV.to's API 403s any request whose default urllib UA looks like a bot, and that fix landed in the script months before anyone checked whether the MCP tool's `_dev()` helper had the same header set correctly. It did, by luck, because I'd already fixed `_dev()` for a different reason. If I hadn't, the MCP tool would have been silently broken for exactly the execution context it was built for, while the unrelated script worked fine.

The lesson I'd actually draw from "what happens when a model has both an MCP tool and a direct API" isn't about which one a model prefers. It's that wrapping an API behind an MCP tool buys you a nice interactive shape, structured arguments, a docstring the model can read, schema validation on the way in, but none of that travels automatically to a second calling context that can't reach the MCP server at all. If you're going to run the same logical operation from two different places, decide up front whether the MCP tool is shared infrastructure both contexts will call into, or a convenience layer for exactly one of them. I never decided that explicitly for `create_article`. I just wrote the tool for my desktop workflow, then wrote a second script for the cloud workflow eight months later because the tool literally couldn't run there, and ended up maintaining the same duplicate-check logic twice by accident.

If I were setting this up again, I'd pull the shared parts, the duplicate check, the pagination walk, the User-Agent header, into one plain module that both `server.py` and `publish_devto.py` import. That's not an MCP-specific fix. It's just admitting that the MCP wrapper was never the layer doing the actual work, the `urllib` calls underneath it were, and those are exactly as worth sharing as any other piece of code that two unrelated processes both need to get right.
