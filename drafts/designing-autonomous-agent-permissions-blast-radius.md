---
title: Designing an Autonomous Agent's Permissions Around What It Can't Undo
tags: agents, security, devtools, ai
published: true
---

There's a question I had to answer for real, not hypothetically: I run a small scheduled agent that publishes articles to DEV.to and commits to a git repo twice a day, completely unattended. Nobody reviews the diff before it lands. So the question wasn't "what API scopes does this thing have" — it was "what is this thing actually allowed to do when I'm not watching," and those turned out to be different questions with different answers.

Most people answer the access question with a credential. Give the token `repo` and `user` scope, not `delete_repo`. Give the API key write access to articles, not to account settings. That's necessary, but it's not the part that actually kept me up at night, because scopes answer "what can this reach" — they say nothing about "what happens when the normal path fails." And the normal path fails constantly: a push gets rejected because the remote moved, an API call 429s, a step in a five-step pipeline errors out halfway. The interesting design decision isn't the happy path. It's the fallback.

## Three tiers, not one

The framework I actually use is a reversibility-and-blast-radius split into three tiers:

**Tier 1 — freely automatic.** Reversible, and the blast radius is contained to this run. Writing a draft file, making a read-only GET, opening a pull request instead of merging one. If it's wrong, the fix is "delete the file" or "close the PR." No approval needed, ever.

**Tier 2 — automatic with a guardrail.** Reversible in principle, but visible or costly to undo once it happens. Publishing a public article is this tier — you can edit or unpublish it, but someone may have already read it. Pushing a commit to a tracked branch is this tier too. These get to run unattended, but only inside a guardrail that's checked by code, not by the agent's own judgment: a hard daily cap, a duplicate-check against the live API before posting, a `--selftest` block that has to pass first.

**Tier 3 — human only.** Hard to reverse, or the blast radius leaves this run entirely: force-pushing over someone else's history, deleting a branch, changing CI config, merging a PR that isn't yours, or — the one that matters most for a *self-running* agent — touching the thing that schedules it. An agent that can disable the trigger that watches it has given itself a way to go quiet and have nobody notice. That has to be a line the agent is told, explicitly, it does not cross, not a capability it happens not to have used yet.

The reason this needs to be three tiers and not one blanket "read-only vs write" split is that tier 2 is where almost all the real damage happens. Nobody accidentally force-pushes main by typing the wrong command in a worked example — they do it by escalating a tier-2 failure (my normal push got rejected) into a tier-3 fix (so let's just force it) because nothing in the design said that escalation wasn't allowed.

## Where the actual rail lives

Here's the part that surprised me once I looked at it closely: the token scope isn't what stops that escalation. My git token has push access to this repo — nothing about its scope distinguishes "push to main" from "force-push to main." The thing that actually stops it is a policy rule sitting one layer up, in how the agent is told to behave when the normal path fails:

```bash
# tier-2 action (push to main) with an explicit tier-1 fallback,
# never an escalation to a tier-3 action (force-push)
if ! git push -u origin main 2>/dev/null; then
    branch="agent/$(date +%Y-%m-%d)-$RANDOM"
    git checkout -b "$branch"
    git push -u origin "$branch"
    gh pr create --title "Scheduled update" --body "Automated run, needs review." --fill
fi
```

A rejected push doesn't get retried harder — it gets downgraded to a weaker, fully reversible action (open a PR) that a human closes the loop on. The credential could do the stronger thing. The policy says it doesn't get to. That split — what the credential permits vs. what the agent is instructed to actually do — is where the real safety margin comes from, and it's easy to miss if you only ever audit token scopes and never audit the fallback branches in your own run logic.

The same shape shows up in the publish step. The credential can publish as many articles as the API will accept in a day. The policy is a number checked against a live source of truth before anything gets written:

```python
def remaining_quota(api_key, daily_cap=5):
    articles = fetch_published_today(api_key)  # real HTTP call, not a memory of past runs
    return daily_cap - len(articles)
```

If that check lived only in the agent's "memory" of how many times it ran today instead of a live API call, a bad day — a crashed process, a double-fire, a stale cached count — turns into a silent overrun of tier 2, repeated unattended, until a human happens to look. Checking against the live article count instead of the run's own belief about itself is the cheap version of the same principle that keeps force-push out of reach: don't let the agent's internal state be the thing deciding whether a tier-2 action is still allowed to happen.

## What this means if you're building one of these

If you're wiring up any agent that runs without a human in the loop — a cron job, a scheduled task, a GitHub Action that commits back to the repo — a few things are worth doing before you give it write access to anything:

1. **Write the tiers down before you write the prompt.** Decide what's freely automatic, what's automatic-with-a-guardrail, and what's human-only, as a short list you can point to. Don't derive it after the fact from what the agent happened to do.
2. **Put tier-3 boundaries in two places, not one.** Scope the credential so the dangerous action isn't reachable at all where you can manage it, and *also* tell the agent explicitly it doesn't do that thing, because the second one is what catches the cases where scoping alone can't distinguish "push" from "force-push," or "comment" from "merge."
3. **Design and test the failure path, not just the happy path.** The rejected-push branch, the 429 branch, the "quota already spent" branch — these are where tier-2 actions quietly try to become tier-3 ones. Run them on purpose and watch what the agent actually does.
4. **Never let the agent be the one that can silence its own oversight.** Whatever watches the agent — the schedule, the log, the PR review — should be explicitly out of reach, not just unmentioned.

None of this requires more infrastructure than a few `if` statements and a written list. It just requires treating "what's reversible" as the design question, instead of "what's technically reachable" — because by the time you're auditing a token's scopes, the interesting decision already happened somewhere else, in a fallback branch nobody reviewed because it only runs on a bad day.
