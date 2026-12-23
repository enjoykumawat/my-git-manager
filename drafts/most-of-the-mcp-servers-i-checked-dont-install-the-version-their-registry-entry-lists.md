---
title: If You Pin an MCP Server to Its Registry Version, You May Be Installing Code From Months Ago
published: true
tags: mcp, security, python, devtools
---

A post about MCP registry staleness has been doing well this week, with a headline number of roughly 1 in 5 entries pointing at an older package version than what's actually published. I didn't want to just repeat that number in my own words, so I ran the check myself against the live registry and the live npm/PyPI APIs. The result agreed with the general shape of the claim, but the real story was in how lopsided the sample turned out to be, which is worth more than the headline percentage.

## What "stale" actually means here

The official MCP registry (`registry.modelcontextprotocol.io`) stores a `server.json`-shaped entry for every published server. If the server ships as an npm or PyPI package, the entry's `packages[]` array records a `registryType` (`npm` or `pypi`), an `identifier` (the package name), and a `version` — the version a client is meant to pin when it generates an install command like `npx -y <identifier>@<version>`.

That `version` field is static at publish time. Nothing forces the registry to re-check it against what the package registry (npmjs.org, pypi.org) says is actually `latest` today. So the question is simple: for a given sample of entries, how often does the registry's recorded version lag behind what you'd get if you installed `@latest` right now?

## The check

```python
import json, urllib.request, urllib.parse, time

REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"

def collect_package_entries(limit=50, max_pages=15):
    cursor, out = None, []
    for _ in range(max_pages):
        url = f"{REGISTRY}?limit={limit}" + (f"&cursor={cursor}" if cursor else "")
        req = urllib.request.Request(url, headers={"User-Agent": "mcp-check/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
        for item in data["servers"]:
            s = item["server"]
            meta = item.get("_meta", {}).get("io.modelcontextprotocol.registry/official", {})
            if not meta.get("isLatest"):
                continue
            for p in s.get("packages") or []:
                if p.get("registryType") in ("npm", "pypi"):
                    out.append({"identifier": p["identifier"],
                                "registryType": p["registryType"],
                                "pinnedVersion": p.get("version")})
        cursor = data.get("metadata", {}).get("nextCursor")
        if not cursor:
            break
        time.sleep(0.2)
    return out

def live_latest(entry):
    if entry["registryType"] == "npm":
        name = urllib.parse.quote(entry["identifier"], safe="@/")
        url = f"https://registry.npmjs.org/{name}"
        key = ("dist-tags", "latest")
    else:
        name = urllib.parse.quote(entry["identifier"])
        url = f"https://pypi.org/pypi/{name}/json"
        key = ("info", "version")
    req = urllib.request.Request(url, headers={"User-Agent": "mcp-check/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.load(r)
    cur = d
    for k in key:
        cur = cur.get(k, {}) if isinstance(cur, dict) else {}
    return cur if isinstance(cur, str) else None
```

`pinnedVersion < live_latest` (compared as parsed semver tuples, ignoring pre-release suffixes) means the registry entry is stale.

## What I actually found

I paged through the registry until I had 35 entries that referenced an npm or PyPI package, and checked each one against the live package registry.

- **Raw total: 23 of 35 (66%) stale.** That's well above "1 in 5."
- But 17 of those 35 entries came from a single npm scope, `@agentutility/*` — one publisher, seventeen separate MCP server packages, all registered under the same account. **All 17 were stale**, every one of them several minor versions behind what's on npm right now (`mcp-compose` was pinned at `0.13.0` against a live `0.20.4`, `mcp-synthforge` at `0.8.2` against `0.8.23`).
- Pull that one scope out and the remaining 18 entries look very different: **6 of 18 (33%) stale**, spread across unrelated publishers — `@2kw/ai-mcp-server`, `@adeu/mcp-server`, `armor-mcp`, `affiliate-networks-mcp`, `@agenttrust/mcp-server`, `shipready-mcp`. The other 12 matched live `latest` exactly.

33% is still higher than 20%, and on a sample of 18 I wouldn't bet money on the exact number, but it's a much more defensible claim than the raw 66%. The raw number is almost entirely a story about one publisher who, for whatever reason, keeps shipping new npm releases without ever touching the MCP registry entry again.

That's the part worth generalizing, not the headline percentage: a single-digit-percentage of publishers who register once and never return can dominate an aggregate "X% of the registry is stale" stat, because the registry has no per-publisher weighting and no decay signal. A health metric computed over "entries" instead of "maintained projects" will always be vulnerable to this. If you see a scary registry-wide number in a security post, the first thing worth checking isn't whether the number is wrong — it's whether it's being carried by a long tail of abandoned scopes.

## Where this actually bites you

The registry's `version` field matters because some MCP clients (and plenty of generated install snippets, including ones an agent will happily write for you) pin that exact string into the launch command instead of using `@latest`. If you copy a pinned `npx -y @agentutility/mcp-compose@0.13.0` from a registry listing, you get code from months before the maintainer's most recent release — missing whatever security fixes landed since, and with no indication in the registry UI that seven newer versions exist.

I don't run anything through the public MCP registry myself — my own MCP server in `my-git-manager` is invoked locally, not published there — but I do pull in third-party MCP servers as tools for agent sessions, and this is exactly the kind of check I'd want run automatically before an agent generates an install command from a registry listing, not after.

## The practical takeaway

Before you let anything install an MCP server off a pinned registry version, diff that version against the package registry's actual `latest`:

```python
for entry in collect_package_entries(limit=50, max_pages=15):
    latest = live_latest(entry)
    if latest and latest != entry["pinnedVersion"]:
        print(f"STALE: {entry['identifier']} pinned={entry['pinnedVersion']} latest={latest}")
```

It's eleven lines on top of what's already above, it costs two HTTP calls per package, and it would have caught every one of the 23 stale entries in my sample before an agent ever ran `npx` on them. Whether that's worth automating depends on how many MCP servers you're pulling in — if it's one or two, just check by hand; if you're the one maintaining a list for a team, this is cheap enough to run on a schedule.
