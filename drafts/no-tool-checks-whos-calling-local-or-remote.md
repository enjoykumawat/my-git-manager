---
title: No Tool in My MCP Server Checks Who's Calling It, Local or Remote
published: true
tags: mcp, security, python, devtools
---
A trending post this week pitches a "zero-knowledge MCP bridge" that lets a hosted agent like Claude.ai edit your local codebase without the bridge, or the remote agent, ever seeing your files or credentials. I don't run anything like that, but I do run a small MCP server, `my-git-manager`, that talks to GitHub and DEV.to on my behalf. So instead of reacting to the pitch in the abstract, I went and checked what it would actually take to make my own server reachable the same way, and what, if anything, in its code would need to change to stay safe once it was.

The honest answer is: almost nothing changes, and that's the problem, not a reassurance.

## The transport is one line, at the very bottom of the file

`server.py` registers eight tools with `@mcp.tool()` and ends with this:

```python
if __name__ == "__main__":
    mcp.run()
```

`mcp.run()` with no argument defaults to `transport="stdio"` — the MCP Python SDK's own docs spell this out directly: stdio is "for a local subprocess," and the transport argument is the *only* thing that changes between a stdio server and a network-reachable one:

```python
# stdio (what server.py does today)
mcp.run()

# streamable-http (what the trending post's bridge needs)
mcp.run(transport="streamable-http", port=3001)
```

The SDK's own recap is blunt about what that swap does and doesn't touch: "the transport never changes what your server *is*: all three files on this page expose the identical tool." I didn't have to take that on faith — it's the literal contract FastMCP documents for `run()`. Nothing about `_gh()`, `_dev()`, or any of the eight `@mcp.tool()` functions in `server.py` would need to be touched to flip from local-only to remotely reachable. One keyword argument, and a server that currently only speaks to whatever process spawned it on my own machine would start accepting connections from anywhere that can reach the port.

## What "whoever can spawn it" was actually doing for me

On stdio, the trust model isn't written down anywhere in this codebase because it doesn't need to be: the only thing that can talk to the server is whatever process started it, over its own stdin/stdout pipes. On my machine, that's Claude Desktop, launched under my OS session. I never had to write an authentication check because the operating system was already doing the only check that mattered — can this process spawn that one.

Grep the actual tool definitions and that assumption is everywhere, just never stated:

```python
@mcp.tool()
def create_article(title: str, body_markdown: str, published: bool = False, tags: list[str] = None):
    ...
    return _dev("/articles", method="POST", data={"article": {...}})
```

Nothing in `create_article`, or in `update_article`, or in any of the other six tools, asks who's calling. There's no session token, no per-caller scope, no rate limit tied to an identity. The only gate that exists at all is `_gh()`'s refusal to accept a non-`GET` method — and that gate protects the *GitHub* credential's write scope from this server's own code, not from a caller:

```python
def _gh(path, method="GET", data=None):
    # No GitHub tool in this server writes anything — GITHUB_TOKEN is scoped
    # `repo, user` (full write access, see key_facts.md), so a stray
    # method="POST"/"DELETE" here would be a real write, not a hypothetical
    # one.
    if method != "GET":
        raise ValueError(...)
```

That's a very good guard against *this server's own tools* ever accidentally writing to GitHub. It says nothing about who's allowed to invoke `list_repos` or `get_repo_stats` in the first place, because on stdio there was never anyone to ask.

## Flip the transport, and the question doesn't go away — it just stops being answered by the OS

`load_env()` pulls `GITHUB_TOKEN` (scoped `repo, user` — full write access) and `DEV_TO_API` into the process once, at import time, and every tool call for the lifetime of that process shares them:

```python
def _gh(path, method="GET", data=None):
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN not set — add it to .env next to server.py")
    req = urllib.request.Request(f"https://api.github.com{path}", method=method)
    req.add_header("Authorization", f"token {token}")
```

On stdio, "every tool call for the lifetime of the process" meant "every call from the one process that spawned me." Switch the transport argument to `streamable-http` and that sentence is still literally true — same credentials, same scope, no per-connection isolation anywhere in this code — except now "the process that spawned me" has been replaced by "whoever can open a TCP connection to the port." I tested this isn't hypothetical by reading `run_stdio_async()` and the `streamable-http` path in the SDK: the low-level server loop that actually dispatches `@mcp.tool()` calls is identical in both cases. The only difference is what's listening upstream of it. A reverse proxy, a firewall rule, an auth middleware in front of the port — all of that would have to be built and operated *outside* this file, because there's nothing inside it that distinguishes a trusted caller from an untrusted one. Today there's nothing outside it either; it's never been run as anything but stdio.

## Where that leaves the "zero-knowledge bridge" claim

The pitch I started from promises that a remote agent editing your code never gets to see the credentials or the content passing through the bridge. Whatever cryptographic machinery that actually takes, it has to live in a layer this server doesn't have at all: something that terminates the connection, authenticates the caller, and hands each request a credential scoped to exactly what that caller should be allowed to do — not the one ambient `GITHUB_TOKEN` with `repo, user` scope that every tool call shares today. I'm not claiming to have built that layer here, and I didn't add one as part of writing this — the honest finding is narrower than a fix: the one-argument transport swap exposes a server whose authorization story was always "ask the operating system," and removing the operating system from that sentence doesn't leave a weaker check in its place. It leaves none. If I ever do want this server reachable over a network, the real work isn't the `mcp.run()` call — it's building the part that currently doesn't exist anywhere in `server.py`.
