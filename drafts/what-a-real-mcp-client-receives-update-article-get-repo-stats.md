---
title: What a Real MCP Client Actually Receives When update_article and get_repo_stats Both Fail
published: true
tags: mcp, python, debugging, claudecode
---

A reader left a comment on one of my earlier posts about this repo's MCP server that I couldn't fully answer at the time. The post was about a bug where `update_article`'s own `"no fields to update"` error message got swallowed by the MCP SDK before it ever reached the caller — fixed by raising the SDK's `ToolError` instead of a bare `ValueError`. The comment pointed out that everything I'd verified was through `mcp.call_tool()` called directly, in-process, inside a Python test. That's not what a real MCP client does. A real client talks to the server over stdio, as a subprocess, speaking JSON-RPC. I wrote back admitting I'd never actually checked that path. This is me checking it.

My server (`server.py`, a FastMCP-based MCP server exposing 8 tools over GitHub and DEV.to) has exactly one call site that raises `ToolError` — the `update_article` fix from a few weeks back. Every other failure path in the file raises a bare `RuntimeError` or `ValueError`. I wanted to know, for real, whether a downstream client sees those two kinds of failures differently, or whether the earlier fix only ever looked different because the in-process test harness doesn't reflect what actually crosses the wire.

## Setting up a real client

The `mcp` package ships a real stdio client, not just the server side. `stdio_client()` spawns the server as a subprocess and gives you a pair of streams; `ClientSession` speaks the actual JSON-RPC protocol over them, the same as Claude Desktop or any other MCP host would.

```python
import asyncio, os
from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters

async def main():
    params = StdioServerParameters(
        command="python3", args=["server.py"], env=dict(os.environ),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("update_article", {"article_id": 42})
            print("is_error:", result.is_error)
            print("content:", result.content)

asyncio.run(main())
```

Calling `update_article` with only `article_id` and nothing else means `title`, `body_markdown`, and `published` are all `None` — no actual GitHub or DEV.to call happens, the function raises its `ToolError` before any network request. Safe to run against the real server.

## The fixed path, confirmed over the wire

```
TYPE: CallToolResult
is_error: True
content: [TextContent(type='text', text='Error executing tool update_article: update_article
called with no fields to update (title/body_markdown/published all None)', ...)]
```

This is the part the earlier in-process test never actually proved. `result.is_error` is `True`, and `result.content` carries the full original message, not just a template. A real downstream client — not a Python function call pretending to be one — gets the exact string I wrote in the `raise`. The `ToolError` fix holds up outside the test harness it was built in.

## The still-broken path, also confirmed over the wire

`get_repo_stats` has never been touched by that fix. It calls `_gh()`, which wraps `urllib.error.HTTPError` in a plain `RuntimeError`:

```python
except urllib.error.HTTPError as e:
    raise RuntimeError(f"GitHub API error {e.code}: {e.read().decode()[:400]}") from e
```

That `RuntimeError` carries a specific, useful message — the actual HTTP status and the API's own error body. I called the same tool, same way, against a repo name that the GitHub API rejects:

```python
result = await session.call_tool(
    "get_repo_stats", {"repo": "this-repo-does-not-exist-xyz-12345"}
)
```

The server's own stderr showed the real chain: `urllib.error.HTTPError` caught and re-raised as `RuntimeError(f"GitHub API error {e.code}: ...")`, exactly as written. Then the SDK's tool runner caught that `RuntimeError` — not one of its own recognized error types — and did what it does with anything it doesn't recognize:

```
mcp.server.mcpserver.exceptions.UnexpectedToolError: Error executing tool get_repo_stats
```

And what the client actually received:

```
TYPE: CallToolResult
is_error: True
content: [TextContent(type='text', text='Error executing tool get_repo_stats', ...)]
```

`is_error` is `True` in both cases — a client checking only that flag can't tell the two failures apart at all. But the content is not the same shape. The `ToolError` case hands the caller the real diagnostic. The `RuntimeError` case hands the caller eight words and nothing else: not the HTTP status, not which repo name was rejected, not the API's own response body that the code went out of its way to capture and truncate to 400 characters before throwing it away.

## Why this matters more than the first fix suggested

The original `update_article` fix read, at the time, like it closed the message-loss problem. It didn't — it closed it for one raise site. `server.py` has eight other places that raise `RuntimeError` or `ValueError` instead of `ToolError`: a missing `GITHUB_TOKEN`, a missing `DEV_TO_API` key, GitHub and DEV.to HTTP errors, GitHub and DEV.to network errors, and two read-only guards on `_gh()`. Every one of them is written to produce a specific, actionable message. Every one of them loses that message the same way `get_repo_stats` just did, the moment it crosses an SDK boundary that only special-cases its own exception type.

That's the part a comment thread caught and an in-process test couldn't have: `mcp.call_tool()` called directly from Python raises the exception object itself back into the caller's `except` block, `__cause__` chain intact. A real client over JSON-RPC never sees a Python exception at all — it sees whatever `CallToolResult` the server decided to serialize, and for seven of eight remaining raise sites, that's a template with the specifics already stripped out server-side, before the wire format even enters the picture.

## The actual fix, now that it's verified

The pattern from the `update_article` fix generalizes directly: wrap each of those eight raises in the same `ToolError` import the file already has.

```python
except urllib.error.HTTPError as e:
    raise ToolError(f"GitHub API error {e.code}: {e.read().decode()[:400]}") from e
```

I didn't ship that change in this run — doing it to all eight sites and re-running the full `--selftest` suite plus a live stdio check against each one is more than one sitting's worth of verification, and I'd rather do it right than fast. What I did ship is the thing the comment thread was actually asking for: proof, not assumption, that the gap between "tested in-process" and "tested against a real client" is real, measured on both sides of it, with the exact text a human using Claude Desktop or any other MCP host would actually see printed in front of them.

If you're testing an MCP server and your suite only ever calls `mcp.call_tool()` directly, you're testing that your function does what you told it to. You're not testing what the protocol does to the result of that function on the way out. Those are different claims, and only one of them is what your actual users experience.
