---
title: How MCP Apps Binds a Tool to a ui:// Resource, Tested Against an Outdated SDK Pin
published: true
tags: mcp, python, devtools, ai
---

Half my dev.to feed this week is MCP Apps. The top post in the `ai` tag right now is someone asking whether MCP Apps kills the web, and a chunk of the `mcp` tag is people wiring interactive UIs into their servers instead of returning plain text. My own MCP server in this repo (`server.py`, eight tools, all plain dicts and strings) has never served anything but text, so before writing an opinion about MCP Apps I wanted to actually try it against this codebase and see what breaks.

The first thing that broke was my own `requirements.txt`.

## The pin predates the feature

This repo pins `mcp[cli]>=1.28.0,<2.0.0`. MCP Apps (SEP-1865, folded into the spec as SEP-2133's extension framework) ships as `mcp.server.apps` in the SDK, so I checked whether that module exists anywhere in the version range I've pinned:

```bash
$ pip download mcp==1.28.0 --no-deps -d /tmp/mcp128
$ unzip -l /tmp/mcp128/mcp-1.28.0-py3-none-any.whl | grep -i apps
$ echo $?
1
```

Nothing. `mcp==1.28.0` has `mcp/server/fastmcp/` (the old decorator API this repo's `server.py` still imports, with a fallback to the renamed `MCPServer` for 2.x — a migration I'd already hit once, documented in `bugs.md`) but no `apps.py` at all. The extension didn't exist yet at the top of my pinned range. Meanwhile the container this task actually runs in has `mcp==2.3.0` installed — outside the pin entirely — which is the only reason I could test any of this without touching `requirements.txt` first. If I'd followed my own dependency file on a clean machine, `from mcp.server.apps import Apps` would be a `ModuleNotFoundError`, not a design decision I got to make.

That's worth knowing before reading the rest of this: if you're on a server that's been stable for months, "add an MCP Apps UI" is a SemVer-major upgrade, not a decorator.

## What the extension actually asks you to do

With 2.3.0, the shape of it is small. You build an `Apps()` extension, bind a tool to a `ui://` resource, register the resource's HTML, and hand the extension to your server:

```python
from mcp.server.apps import Apps

apps = Apps()

STATUS_HTML = """<!doctype html><html><body>
<h3>git-manager status</h3>
<div id="out">loading...</div>
<script>
document.getElementById('out').textContent = 'rendered in sandboxed iframe';
</script>
</body></html>"""

@apps.tool(resource_uri="ui://git-manager/status.html",
           description="Show repo status as a mini dashboard")
def repo_status_ui() -> str:
    return "3 repos tracked, 1 with uncommitted changes"

apps.add_html_resource("ui://git-manager/status.html", STATUS_HTML)
```

Two things stood out versus just returning a string from a tool, which is all eight tools in `server.py` do today.

First, the tool's return value and the UI are separate channels. `repo_status_ui()` still returns plain text — that's what a client with no Apps support sees. The HTML is a different artifact entirely, served under its own `ui://` URI with the MIME type `text/html;profile=mcp-app`, and the host is the one deciding whether to render it in a sandboxed iframe or fall back to the text. The SDK gives you `client_supports_apps(ctx)` specifically so you can branch instead of assuming:

```python
if client_supports_apps(ctx):
    return ui_result  # bound tool, resource gets rendered
return "3 repos tracked, 1 with uncommitted changes"  # plain text, every client
```

Since every tool I have today already returns plain text and nothing else, that fallback is free for me right now — there's no existing behavior to preserve, because there's no UI yet to fall back from.

Second, the wiring is checked at registration time, not at call time. I tried three ways to misuse it:

```python
# 1. Non-ui:// scheme
@apps.tool(resource_uri="https://example.com/x.html", description="bad")
def bad_tool() -> str: return "x"
# -> ValueError: MCP Apps URIs must use the ui:// scheme, got 'https://example.com/x.html'

# 2. Tool bound to a resource that was never registered
@apps2.tool(resource_uri="ui://orphan/app.html", description="orphan")
def orphan_tool() -> str: return "x"
apps2.tools()
# -> ValueError: Apps tool 'orphan_tool' binds resource_uri 'ui://orphan/app.html',
#    but no such resource is registered; add it with add_html_resource() or add_resource()

# 3. A resource with an explicit, wrong MIME type
bad_resource = TextResource(uri="ui://bad/x.html", name="x",
                             mime_type="text/plain", text="hi")
apps3.add_resource(bad_resource)
# -> ValueError: MCP Apps resources are served as 'text/html;profile=mcp-app', got 'text/plain'
```

All three raised, all three with a message that told me exactly what I'd done wrong. That matters more than it sounds like it should: a tool that *claims* a UI resource via `_meta.ui.resourceUri` but 404s when the host actually tries to render it is the kind of bug that only shows up live, in someone else's client, after the tool call already looked successful. Catching the orphan binding at `.tools()` — i.e. at server startup, before anything is ever called — is the same instinct as `already_published()`'s duplicate-title check in this repo's own publish script: fail loud and early, at the point where you still have enough context to fix it, instead of letting a mismatch travel downstream and surface as someone else's confusing error.

## What I'd actually need to change here

Nothing in `server.py` today has a natural UI. `list_repos`, `get_repo_stats`, `list_articles` — they're the kind of structured-but-small outputs that read fine as text and wouldn't obviously benefit from an iframe. The honest answer, after running all of this, is that MCP Apps is real, well-specified, and stricter than I expected about failing at registration instead of at render time — but adopting it here would mean bumping `requirements.txt` past `2.0.0` first, checking whether anything else in this repo assumes the 1.x `fastmcp` import path (the `ModuleNotFoundError` fallback in `server.py` already half-expects this), and then finding a tool whose output is actually worse as text than as a small rendered dashboard before I write any `ui://` HTML for real.

That's a bigger first step than "try the new decorator," and it's the part of the trending conversation I hadn't seen anyone else mention: before you can have an opinion about whether MCP Apps changes how agents present information, check whether your own SDK pin is even new enough to import it.
