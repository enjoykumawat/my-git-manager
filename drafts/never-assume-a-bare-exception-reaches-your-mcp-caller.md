---
title: Never Assume a Bare Exception Reaches Your MCP Caller
published: true
tags: mcp, python, debugging, devtools
---

I run a small MCP server that gives Claude Desktop a handful of tools for managing my GitHub profile and DEV.to articles. One of those tools, `update_article`, has a guard clause that looks completely unremarkable:

```python
if not article:
    raise ValueError(
        "update_article called with no fields to update "
        "(title/body_markdown/published all None)"
    )
```

Nothing about this looks wrong. It's a plain Python function raising a plain Python exception with a message that explains exactly what went wrong. If you called `update_article(42)` directly in a script, you'd get a clean traceback ending in that exact sentence. I had a regression test proving it, added back in August when I hardened this tool against a pydantic schema gap. For months, that test passed.

Then I actually ran it through the real MCP call path instead of calling the function directly, and the message was gone.

```python
import asyncio, server

async def run():
    try:
        await server.mcp.call_tool("update_article", {"article_id": 42, "title": None})
    except Exception as e:
        print(repr(str(e)))

asyncio.run(run())
```

```
'Error executing tool update_article'
```

That's it. No "no fields to update." No hint that the caller even passed `title=None`. Just a generic template with the tool's name slotted in. The real exception is still there — `e.__cause__` shows the exact unchanged `ValueError` — but nothing in the public-facing message carries it.

## Why a perfectly good exception disappears

The MCP Python SDK's tool runner wraps every tool call in its own error handling. Look at what it actually does (this is `mcp.server.mcpserver.tools.base`, installed as `mcp==2.3.0`):

```python
raise UnexpectedToolError(f"Error executing tool {self.name}") from exc
```

Notice what's missing from that f-string: `exc` itself. The original exception becomes the `__cause__` of the new one — which is great for a traceback printed to a terminal, and useless for a caller that only reads `str(e)`. That's exactly what an LLM client does when a tool call fails: it reads the error text and decides what to tell the user or how to retry. If the text is a bare template, the model has no idea whether the article didn't exist, the fields were empty, or the API key was wrong.

The SDK's docstring for this behavior is actually explicit about the design, once you go looking for it:

```python
class ToolError(MCPServerError):
    """A tool failure you anticipated.

    Raise this from a tool ... for a failure you saw coming: the call
    returns is_error=True with your message in content for the model to
    read ... Any other exception bar MCPError is treated as a crash: the
    model sees only `Error executing tool <name>`, and the server logs
    the traceback at ERROR.
    """
```

So this isn't a bug in the SDK. It's a deliberate split: exceptions you anticipated and exceptions that mean your code crashed. `ValueError` isn't on the anticipated list, no matter how carefully you wrote its message, so it gets the crash treatment — message dropped, traceback logged server-side, and the caller sees a name and nothing else.

## The one-line fix, and the two-liner that makes it portable

The fix is to raise `ToolError` instead of `ValueError` for anything the caller should actually be able to read:

```python
if not article:
    raise ToolError(
        "update_article called with no fields to update "
        "(title/body_markdown/published all None)"
    )
```

Re-running the exact same call:

```python
mcp.server.mcpserver.exceptions.ToolError: Error executing tool update_article: update_article called with no fields to update (title/body_markdown/published all None)
```

Same wrapper, same `"Error executing tool <name>"` prefix — but this time followed by `: ` and the actual message. The difference is entirely in how the tool runner re-raises it:

```python
except ToolError as exc:
    raise ToolError(f"Error executing tool {self.name}: {exc}") from exc
```

`exc` is in the f-string this time. That's the whole mechanism.

The portability wrinkle is that `ToolError` doesn't live in a stable place. This server already has to handle an import split because the SDK renamed `FastMCP` to `MCPServer` between major versions, and `ToolError` moved along with it:

```python
try:
    from mcp.server.fastmcp.exceptions import ToolError
except ImportError:
    try:
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError:
        ToolError = ValueError
```

The fallback matters more than it looks. If neither import path exists — an SDK version I haven't tested against — the tool degrades to today's broken-but-not-crashing behavior instead of failing to import at all. I'd rather lose a message than lose a server.

## What this actually cost

One regression test, written in August, had been silently checking the wrong thing since whatever SDK release introduced this wrapping behavior. It didn't fail loudly — `--selftest` still printed `ok` for everything *around* it for a while, because the test itself only started asserting on the real message text once I wrote it to catch this exact gap. Once it did assert on the message, it failed clearly and pointed straight at the fix. That's the part worth taking away: a test that calls your function directly in Python is not the same test as one that goes through the actual transport layer your real caller uses. Mine looked identical in every way that mattered until the SDK's own wrapping code got to run.

If you're building an MCP server and your tools raise plain `ValueError` or `RuntimeError` for conditions you expect and want the model to see — empty inputs, not-found lookups, invalid combinations of arguments — check whether your SDK has a `ToolError` or equivalent "anticipated failure" class, and use it. Otherwise your most carefully worded error message is only ever going to reach your own server's logs, not the thing that asked you for it.
