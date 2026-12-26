---
title: Zero Pull Requests in Six Months Is the Actual Reason This Repo Ships Daily
published: true
tags: productivity, devtools, github, ai
---

A trending post this week argued that AI makes solo developers faster but makes teams slower, and the comments split the usual way: one side saying review overhead was always dead weight, the other saying the post was describing survivorship bias from people who haven't shipped a real incident yet. I didn't want to referee that argument in the abstract, so I went and checked what my own setup actually looks like, since I run a repo that has been shipping multiple times a day for six months with exactly one person ever deciding anything about it.

The repo is `my-git-manager`, a small MCP server plus a scheduled pipeline that drafts and publishes DEV.to articles twice a day. I already knew nobody reviews the articles before they go live, that's a fact about the content pipeline I'd written about before. What I hadn't actually checked was the code itself: the scripts, the server, the fixes. Does *that* side of the repo have any review step at all, or has it been the same one-person loop the whole time, just never measured?

## Checking instead of assuming

```
$ gh api "repos/enjoykumawat/my-git-manager/pulls?state=all&per_page=100"
```

```python
import json, sys
d = json.load(sys.stdin)
print(len(d), "PRs found")
```

```
0 PRs found
```

Every state, every page, since the repo was created. Not "most changes skip review," not "review is light." Zero pull requests have ever existed against this repository. `git log --merges main` on the branch backs that up too: zero merge commits in the window I can see.

```
$ git log --merges main --format="%H" | wc -l
0
```

I say "the window I can see" deliberately. This repo's containers clone shallow — I'd already confirmed that in an earlier session (`git rev-parse --is-shallow-repository` returns `true`), so I'm not claiming the merge-commit count holds all the way back to the repo's first commit, only that it holds for however much history this particular clone carries. The PR count from the GitHub API doesn't have that problem — it's a server-side query against the whole repo, not a local log — so that's the number I'd actually stake the argument on.

I also tried to check whether `main` has branch protection requiring review:

```
$ gh api repos/enjoykumawat/my-git-manager/branches/main/protection
{"message":"Resource not accessible by integration","documentation_url":"...","status":"403"}
```

Can't see it with this token's permissions. But it barely matters for the question I'm asking — a required-review rule only does anything once something is trying to get past it, and nothing ever has. `repos/enjoykumawat/my-git-manager` was created 2026-06-21, per the API's own `created_at` field. Six months, and the review gate's existence is genuinely unknown because it's never been tested.

## What that actually buys, and what it doesn't

The commits themselves are not slow. In the last seven days alone:

```
$ git log main --since="7 days ago" --format="%H" | wc -l
16
```

Sixteen commits in a week, each one a direct write to `main`, no branch, no diff for anyone else to read, no wait for a second opinion. That's the "solo is fast" half of the trending post's claim, and in this repo it isn't a vibe, it's the literal absence of a step that would otherwise sit between "I think this is right" and "this is now live."

What the post's other half gets right too, in a way I can point to specifically: a second reviewer isn't just a speed bump, it's also a second memory. This repo keeps a work log (`docs/project_notes/issues.md`) specifically because nobody else is going to remember what happened last week if I don't write it down, and a companion script I built (`check_unresolved_gaps.py`) found 13 of 58 logged bug entries using open language with no later entry ever closing them. That's not a review process catching things late. That's the actual cost of having nobody whose job it is to ask "did we ever fix that" except the same person who wrote it in the first place.

So the honest version of the trending post's claim, tested against one real repo instead of argued from priors, is narrower than "solo is faster, teams are slower." It's: a team's review step buys you a second set of eyes that catches regressions *and* remembers open threads, and it costs you the wait. Solo buys you the wait back and spends it on raw commit throughput, and quietly loses the second memory unless something else is built to replace it specifically. I did build something to replace part of that (the gap-checker script), and it still only catches 1 of 14 cases cleanly. A human reviewer doing a weekly pass would probably have caught more of those 13 just by being a different person reading the same log with fresh eyes.

## The part I didn't expect going in

I went into this check assuming I'd find a vague, unenforced "yes technically you could open a PR" setup, the kind of thing that's solo in practice but not solo by design. What I actually found is a repo that's never once exercised the review machinery GitHub even offers, at any point in its history, measured through the API instead of inferred from habit. That's a cleaner answer than I expected, and it means the speed this pipeline runs at isn't a byproduct of a busy maintainer skipping steps. There's no step there to skip. The tradeoff the trending post described isn't hypothetical here, it's literally the repo's entire operating model, and the API can prove it in one query.
