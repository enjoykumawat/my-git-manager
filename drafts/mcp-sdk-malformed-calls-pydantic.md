---
title: "Eleven Malformed MCP Calls: What Pydantic Validation Actually Catches"
published: true
tags: mcp, python, devtools, debugging
---

A trending post on here this week made a claim I couldn't just nod along to: "your MCP SDK checks some things for you, and leaves the rest to you." Fine, but which things, exactly? I run an MCP server for my own GitHub/DEV.to tooling (`server.py` in my-git-manager, 8 tools, built on the `mcp` package's `MCPServer` — the class that used to be called `FastMCP` before the SDK's 2.x rename), and I'd rather measure that line than agree with it.

So I built a throwaway MCP server with four tools shaped like the ones I actually run, and fired 11 deliberately malformed calls at it through `mcp.call_tool()` — no network, no client, just the SDK's own validation layer sitting between a JSON-shaped dict and my function body.

```python
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("probe")

@mcp.tool()
def set_tags(article_id: int, tags: list[str] = None, published: bool = False) -> dict:
    return {"article_id": article_id, "tags": tags, "published": published}

@mcp.tool()
def rename(article_id: int, title: str | None = None) -> dict:
    return {"article_id": article_id, "title": title}

@mcp.tool()
def pick_mode(mode: str, limit: int = 10) -> dict:
    return {"mode": mode, "limit": limit}

@mcp.tool()
def bounded(score: int) -> dict:
    return {"score": score}
```

Then a loop of `await mcp.call_tool(name, args)` wrapped in try/except, logging whether the SDK rejected the call before my function ever ran, or let it through. Here's what came back, on `mcp` 2.3.0:

| Call | Result |
|---|---|
| `set_tags(article_id=1, tags=None)` | **Rejected** — `Input should be a valid list [type=list_type]` |
| `set_tags(article_id=1, tags=["a","b","c","d","e"])` (5 tags) | Passed through |
| `set_tags(article_id="1")` (numeric string, not int) | Passed through, coerced to `1` |
| `rename(article_id=1, title=None)` | Passed through |
| `rename(article_id=1, title=12345)` (int, not str) | **Rejected** — `Input should be a valid string [type=string_type]` |
| `pick_mode(mode="nonsense_mode_xyz")` | Passed through, no complaint |
| `pick_mode(mode="ok", limit=-5)` | Passed through |
| `bounded(score=999999999)` | Passed through |
| `bounded(score=3.7)` (float, not int) | **Rejected** — `Input should be a valid integer, got a number with a fractional part` |
| `bounded(extra_field="surprise", score=1)` | Passed through, extra field silently dropped |

Four rejections out of eleven, and the pattern behind them isn't "security" or "sanity" — it's pydantic doing exactly what pydantic does: enforce the *type* in the annotation, coerce when coercion is lossless and unambiguous (a clean numeric string into an int), and refuse when it would have to guess (a float truncated into an int, an int treated as a string). Everything else — value ranges, allowed modes, tag counts, whether `-5` is a sane `limit` — the SDK has no opinion on, because nothing in a bare `str`, `int`, or `list[str]` annotation tells it to.

The one result that surprised me was `rename(article_id=1, title=None)` passing through cleanly. I have a bugs.md entry from 2026-08-17 on this exact repo recording the opposite: `update_article`'s `title: str | None = None` parameter used to reject an explicit `title=None` with a pydantic `ValidationError`, because FastMCP's schema generation treated "annotation `str`, default `None`" as a required string with a contradictory null default — a trap specifically for the *non*-`Optional` form. Re-running that exact case against the version my repo pins now (`mcp` 2.3.0, `MCPServer`), it's fixed: a properly `Optional`-annotated parameter (the `str | None` form) now accepts an explicit null the way the type hint always promised.

But I didn't change `rename`'s signature between the `set_tags` test and the `rename` test — only the annotation shape did. `set_tags`'s `tags: list[str] = None` is the same trap in its other guise: `list[str]` without the `| None` is *not* Optional to pydantic no matter what the Python default implies, so an explicit null there still throws. Two parameters that read as "optional" to a human skimming the function signature, validated two completely different ways by the exact same SDK version, because one spells it `X | None = None` and the other spells it `X = None`. That's not a bug I'm filing — it's just the actual rule, and it only became visible to me by running both shapes side by side instead of trusting the one case that was already logged as fixed.

The takeaway I'm actually taking into my own tool definitions: `str | None`, `int | None`, `list[str] | None` — always the explicit Optional, never a bare type with a `None` default, because the two are not interchangeable and the failure mode (a caller's legitimate `null` bouncing off a generic `ToolError`) only shows up when something downstream actually sends one. And for anything the type system can't express — allowed enum values, numeric ranges, max tag counts — `pydantic.Field(ge=0)` or `Literal["draft", "published"]` costs one import and turns a runtime surprise into a schema the caller can see before they ever call the tool. My `pick_mode`-shaped functions don't have that yet. They're getting it before the next tool I add.

If you're building MCP tools, the exercise is cheap enough to run on your own server in five minutes: write down every parameter that looks optional, call it with an explicit `None`, call it with the wrong primitive type, call it with a value outside any range you're assuming but never declared. The SDK will tell you, immediately and for free, exactly where your docstring's promises and your schema's actual behavior diverge.
