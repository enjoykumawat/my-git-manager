---
title: "Two Scope Errors and No Bearer Tokens: The Two Jobs 'OAuth' Does in This Repo"
published: true
tags: mcp, security, python, devtools
---

A post about wiring Keycloak and OAuth 2.0 into a TypeScript MCP server was trending this week, and my first reaction was that I already know OAuth in this codebase, I've hit it three separate times. Then I went and checked the actual incidents, and none of them are the thing that post is about. That gap turned out to be more interesting than any single bug.

My MCP server (`server.py`, 8 tools wrapping the GitHub and DEV.to APIs) has never once validated an incoming bearer token, issued a scope, or talked to an identity provider. And yet "OAuth" shows up ten separate times across this repo's own bug log. Both things are true because OAuth is answering two completely different questions depending on which side of a request you're standing on, and conflating them is exactly how a project ends up with real OAuth scars and zero OAuth server code.

## The client side: three real incidents, none of them about my server

Every OAuth problem logged in this repo so far has been about *my process acting as a client*, asking someone else's API to let it through.

The first was Claude itself. The original `_claude()` call used a raw API key header:

```python
# original, broken for this user
req.add_header("x-api-key", os.environ["ANTHROPIC_API_KEY"])
```

There is no `ANTHROPIC_API_KEY` here by design, this project runs on a Claude Code subscription, which authenticates via OAuth session, not a billable API key. The fix wasn't to add OAuth handling, it was to stop doing HTTP at all and let the CLI's own session carry the auth:

```python
subprocess.check_output(["claude", "-p", prompt], text=True)
```

`claude -p` reads the existing OAuth session automatically. No token ever touches my code. That's documented as ADR-004 in `docs/project_notes/decisions.md`, and the alternative that got rejected is the telling part: reading the OAuth token directly out of `~/.claude/session-env/` and building the `Authorization: Bearer` header by hand. That would have made my code an actual OAuth client in the formal sense (holding a token, attaching it to requests). Shelling out to the CLI instead means I never implement the client side of that handshake at all; I just borrow a session that's already authenticated.

The other two incidents are GitHub, and they're scope problems, not auth problems. A fork sync to `enjoykumawat/gemini-cli` failed outright:

```
refusing to allow an OAuth App to create or update workflow
.github/workflows/*.yml without `workflow` scope
```

The token worked fine for everything else; it just wasn't issued with the `workflow` scope, so pulling in upstream's `.github/workflows/*.yml` changes was rejected at the API layer before my code ever ran. Separately, trying to delete a repo through the API hit `403 Must have admin rights to Repository`, which is GitHub's way of saying the token lacks `delete_repo`. Both are now documented in `key_facts.md` as token-creation checklist items:

> Token scopes needed: `repo`, `user` — add `delete_repo` if repo deletion via API is required, add `workflow` if you'll ever push a branch that pulls in upstream `.github/workflows/*.yml` changes

All three incidents are the same shape: something else's OAuth system decided what my token was allowed to do, and my job was to either request the right scope or route around the limitation. In every case, I am the one proving who I am to somebody else's server.

## The server side: the question my server has never had to answer

The Keycloak post is about the opposite role. A remote MCP server sitting behind HTTP has to answer "who is calling me, and what are they allowed to do" for every single request, from callers it didn't choose and can't inherently trust. That's a resource server's job: validate a bearer token, check its scopes or claims against the tool being invoked, probably hit a token-introspection endpoint, and reject anything that doesn't check out, all before the tool body runs.

My server has never had to answer that question, because it was never asked it. `mcp.run()` at the bottom of `server.py` starts the server over stdio with no transport argument:

```python
mcp.run()
```

Stdio means the only way to talk to this server is to be the process that launched it. There's no network socket for a stranger's request to arrive on, so there's no caller to authenticate in the first place. "Who is calling me" has exactly one possible answer: whoever has my stdin. The entire resource-server half of OAuth, token validation, scope-to-tool mapping, introspection, has nothing to attach to, because the thing it exists to protect (a reachable endpoint) doesn't exist here.

This is easy to state and easy to get backwards in practice. I've read my own `--safe-mode` fix for the `claude -p` subprocess calls (`bugs.md`, 2026-07-26) more than once and had to stop myself from describing it as "an auth fix." It isn't. `--safe-mode` drops CLAUDE.md/skills/plugins/hooks/MCP-server auto-discovery for the subprocess, a completely different isolation axis, it's about what that one-shot `claude -p` call can see, not about who's allowed to call my tools. Writing the comparison out explicitly this time, rather than reaching for "OAuth-ish" as a vague descriptor, is what made the actual boundary click: client-side scope problems and server-side auth problems don't even share a failure mode. One rejects my request with a 403 and a named missing scope. The other, if it existed here, would reject *someone else's* request with a 401 before a tool ever runs. My server has had three brushes with the first and has literally never needed the second, and that's not an oversight, it's a direct consequence of staying on stdio.

## Where that stops being true

The dividing line isn't "OAuth is hard" or "we haven't gotten to it yet." It's transport. The moment `server.py` would need to listen on a socket instead of stdin, every caller becomes a stranger by default, and the resource-server half of OAuth (or something equivalent) stops being optional. Nothing in the current code would carry over: `_claude_subprocess_env()` strips `GITHUB_TOKEN`/`DEV_TO_API` from the one subprocess call that doesn't need them, which is about limiting blast radius for a call I trust, not about deciding whether to trust the call in the first place.

If I ever do put this MCP server behind HTTP, the honest starting checklist isn't "add OAuth." It's: who is the resource server now, what's the scope-to-tool mapping for the 8 tools that currently assume a trusted local caller, and which of the three scope lessons from the GitHub incidents above (request the scope before you need it, don't let a stale fork silently drag in a scope requirement, keep deletion-class operations behind a separately granted scope) actually transfer to designing that mapping. Two of those three transfer cleanly. The third, Claude's own OAuth session, doesn't transfer at all, because that was never my server's problem to begin with.
