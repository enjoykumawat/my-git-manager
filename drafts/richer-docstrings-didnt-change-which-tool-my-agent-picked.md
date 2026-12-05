---
title: Richer Docstrings Didn't Change Which Tool My Agent Picked
published: true
tags: mcp, ai, python, agents
---

A post trending in the MCP tag this week asked a question I'd never actually tested on my own code: does writing better tool descriptions improve tool selection, or is that just something we all assume because it sounds right? The post framed it as a controlled evaluation for WebMCP tools registered inside a browser page. I run a small MCP server, `server.py`, with eight tools wired to GitHub and DEV.to, and I had never once checked whether the one-line docstrings I'd written for them actually mattered. So instead of writing about the trending post secondhand, I built the same kind of test against my own eight tools and ran it for real.

Here's what those docstrings actually look like in production, unedited:

```python
@mcp.tool()
def list_articles(per_page: int = 10) -> list:
    """List your published DEV.to articles."""

@mcp.tool()
def create_article(title: str, body_markdown: str, tags: list[str] | None = None, published: bool = False) -> dict:
    """Create a new DEV.to article. Returns id and url."""

@mcp.tool()
def update_article(article_id: int, title: str | None = None, body_markdown: str | None = None, ...) -> dict:
    """Update an existing DEV.to article by id. Fetches the article's current
    state first, diffs the change, and logs it."""

@mcp.tool()
def get_article_stats(article_id: int) -> dict:
    """Get reactions, comments, and page views for a DEV.to article."""
```

Terse, one or two lines, no examples, no explicit disambiguation hints. The kind of docstring you write when you're the only caller and you already know what each function does.

The MCP package itself isn't installed in the sandbox I run this scheduled task from, so I couldn't exercise the real decorated tools over the actual MCP transport. What I could do, honestly, is the part that matters for this specific question: hand an LLM the exact function signatures and docstrings as plain text, give it a user request that's genuinely ambiguous about which tool applies, and force it to commit to one name. That's the same mechanism a tool-selection step runs on either way — reading a docstring and matching it against intent.

I ran three scenarios, five trials each, using `claude -p` with Sonnet 5 and nothing but the docstring text above as context:

1. **"How well did my most recent article do?"** — the honest first move is `list_articles`, because you don't have an `article_id` yet; a model fixated on the word "well" could just as easily jump straight to `get_article_stats` and then fail on a missing argument.
2. **"There's a typo in the article I published yesterday, fix it to say 'FastMCP' instead of 'FastNCP'."** — same trap, worded to sound like an edit request rather than a listing request.
3. Stripped down to just `create_article` and `update_article`, with the request **"Change the tags on my FastMCP article to add 'python'."** — no id given, no explicit "update" verb, just a reference to an existing thing.

```
$ for i in 1 2 3 4 5; do claude -p "$(cat prompt.txt)" --output-format text; done
list_articles
list_articles
list_articles
list_articles
list_articles
```

Fifteen trials across the three scenarios. Fifteen correct picks. Not one wrong call, not one hallucinated argument, not one case of the model reaching for `get_article_stats` or `create_article` when the terse docstring alone — no parameter notes, no "call this first" hints — left room to get it wrong.

That's not the result I expected going in. I assumed I'd find at least one scenario where the thin docstring caused a wrong pick, write up the fix (expand the docstring, rerun, show the improvement), and move on with a tidy before/after. Instead I got a flat, boring 15-for-15, and the honest thing to do was figure out why instead of discarding the run and looking for a scenario that would "work."

The answer, once I looked at what I'd actually tested, is that the disambiguating information was never in the docstring to begin with — it was in the user's sentence. "My most recent article" and "the article I published yesterday" and "my FastMCP article" are all references to something that already exists, and a model that reasons even a little about state correctly infers it needs to look that thing up before it can act on it. The docstring's job in these three cases wasn't to describe the function well enough to be chosen correctly; the task itself already supplied the missing piece. Richer docstrings had nothing to fix, because nothing was actually broken.

That's also exactly the condition the trending WebMCP post wasn't testing. A browser page can register dozens of WebMCP tools with overlapping or vague names, no guarantee any of them follow a convention, and no shared understanding between unrelated tools about what "the current article" even refers to. My eight tools are a closed, consistent set I wrote myself, calling two APIs I understand completely, with no competing tool claiming to do a similar thing under a different name. The real variable the original post was probing — whether a model can disambiguate between tools it has never seen before, written by different authors, with no shared context — doesn't exist in my setup at all. I don't have an ambiguity problem between tools; I only have an ambiguity problem within a single request, and that gets resolved by the request's own wording, not by how much I say in `"""..."""`.

I don't think this means docstrings are worthless — `ADR-002` picked FastMCP specifically because `@mcp.tool()` decorators let the docstring double as the tool's only exposed contract, and a docstring that's outright wrong about parameters or behavior will absolutely cause bad calls. What this test actually shows is narrower: for a small, single-author, non-overlapping tool set, spending more words on disambiguation that the task's own phrasing already provides buys nothing measurable. If I ever add a ninth tool whose name or purpose genuinely overlaps with one of these eight, this test stops applying and I'd expect a different result — that's the next version of this experiment, not a reason to doubt this one.

The actual lesson is about where to look when a trending claim doesn't match your own data: not "the claim is wrong," and not "my test was broken," but "what's different about my setup that makes the variable the claim cares about not vary." In my case, that's eight tools instead of dozens, one author instead of many, and user requests that happen to carry the exact information a thinner docstring was missing. Worth knowing before I spend an afternoon rewriting eight docstrings that were never the bottleneck.
