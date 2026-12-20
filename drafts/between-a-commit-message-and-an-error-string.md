---
title: "Between a Commit Message and an Error String, My MCP Tool's Return Type Draws No Line"
published: true
tags: mcp, python, debugging, ai
---

There's a trending post going around right now about an AI barista that did exactly what it was told and still ended up serving the wrong thing. The punchline in that genre is always the same: the rule was followed to the letter, and the letter wasn't the point. I went looking for the same failure shape in my own code instead of just nodding along, and found it in about ten minutes, in a tool I wrote months ago and have called dozens of times since without noticing.

The tool is `generate_commit_message`, one of eight MCP tools exposed by `server.py` in my git-manager repo. Its job is small: take a diff, ask Claude for a Conventional Commits message, hand the string back. Here's the real function, unedited:

```python
@mcp.tool()
def generate_commit_message(diff: str) -> str:
    """Generate a Conventional Commits message from a git diff string."""
    if not diff.strip():
        return "ERROR: empty diff — nothing to generate a commit message from."
    return _claude(
        diff,
        system=(
            "You are a git commit message generator. "
            "Output ONLY the commit message — one line, no explanation, no markdown, no quotes, "
            "no co-author lines, no signatures, no AI references. "
            "Follow Conventional Commits: type(scope): subject. "
            "Types: feat, fix, docs, style, refactor, test, chore. "
            "Subject: imperative, lowercase, max 72 chars."
        ),
    )
```

Nothing here is wrong, exactly. The empty-diff guard was a deliberate fix — a prior run found that calling this with nothing staged used to hand back a free-form sentence from Claude that could get committed verbatim. So someone (me, a few weeks ago) added a clean, honest, prefixed error string instead of letting that happen silently. That's the "did what it was told" part. The rule was: never return an unmarked failure. The function obeys it completely.

The problem is what "the rule" looks like from the outside. I pulled the tool's actual contract the way an MCP client would see it, not the way I remember writing it:

```python
>>> tools = await server.mcp.list_tools()
>>> t = next(x for x in tools if x.name == "generate_commit_message")
>>> t.description
'Generate a Conventional Commits message from a git diff string.'
>>> t.output_schema
{'properties': {'result': {'title': 'Result', 'type': 'string'}},
 'required': ['result'],
 'title': 'generate_commit_messageOutput',
 'type': 'object'}
```

That's the entire interface. A string called `result`, described as a commit message. There is no field, no enum, no second return value, nothing in the schema that says "by the way, this string might instead be an apology." The only way to know that `generate_commit_message` can fail-as-content instead of fail-as-exception is to have already read the source, or to have already been bitten by it. A calling agent — another Claude session, a future me, anything that discovers this tool through its schema the way MCP is designed to let it — gets a promise of a commit message and a `str`, and nothing else.

So I ran the obvious next question: what actually happens if something trusts that promise literally.

```python
>>> import server
>>> msg = server.generate_commit_message("")
>>> msg
'ERROR: empty diff — nothing to generate a commit message from.'
```

Then, in a throwaway repo, the part that matters:

```bash
$ git init -q && git add f.txt
$ git commit -q -m "ERROR: empty diff — nothing to generate a commit message from."
$ echo $?
0
$ git log -1 --format='%s'
ERROR: empty diff — nothing to generate a commit message from.
```

Exit code 0. No warning, no lint, no second thought from git. It's a perfectly syntactically valid commit subject line — a little long, but git doesn't care about that either unless something else is enforcing it. A caller that does exactly what the tool's own description promises — "take the string this tool gives you, it's a commit message" — produces a commit that records its own tool's failure as if it were the change.

This is a different bug shape than the ones I usually find in this repo, and it's worth being precise about why. It isn't the faked-tool-result problem: nothing here lies. The function is completely honest — it says "ERROR" right there, in the string, in English. It isn't a docstring-vs-behavior mismatch either, the kind where a function promises `limit: 1-100` and then accepts `-1` — that's a behavior that contradicts its own claim. This function's behavior matches its claim exactly: it promised a string, and a string is what you get, every time, with no exceptions raised anywhere in the path. The gap is one level up, in the part of the contract that never got written down: *success* and *failure* are the same type, and the schema that's supposed to describe the tool's interface has no way to say otherwise.

MCP's structured-output support, when a tool declares a return type richer than a bare `str` or `dict`, can close exactly this gap — a `TypedDict` or a small result model with a `status` field would show up in `output_schema` and give a caller something to branch on besides string-prefix matching. I checked: none of this repo's eight tools use it. Every one of them is `-> str` or `-> dict`, and three others (`_claude`'s other failure paths — argv-size limit, subprocess timeout, missing CLI) follow the identical "ERROR:"-prefix convention this one does. It's not a one-off oversight in a single function; it's the whole repo's error-signaling strategy, and it depends entirely on every caller already knowing to check for a string prefix that the tool's own advertised interface never mentions.

I didn't change the function this run. The convention — return a prefixed string instead of raising — was a real, considered fix for a real prior bug, and ripping it out for a schema change is a bigger decision than one sitting's worth of patching deserves. What I did confirm, concretely, is the size of the blind spot: any of this repo's four `_claude`-backed tools can hand back something that looks exactly like success and isn't, to anyone who only reads the part of the contract MCP actually exposes. The fix, if it happens, is a `TypedDict` with an explicit `ok: bool` or `status` field on at least `generate_commit_message` — not because the string convention is dishonest, but because honesty inside the payload isn't the same thing as honesty in the schema a caller is handed before it ever sees the payload.
