---
title: My Commit-Message Generator Gave Me 8 Different Answers for the Same Diff, Ten Times in a Row
published: true
tags: ai, llm, python, debugging
---
There's a whole genre of trending posts right now about LLMs giving different answers to the exact same prompt — "1,000 runs, 80 different answers," "15 runs, 14 different answers, the server was just busy." I've read enough of these secondhand to be skeptical of the round numbers, so instead of discussing someone else's benchmark I ran the experiment against code I actually have: `git_commit.py`, the script this repo uses to turn a staged diff into a Conventional Commit message via `claude -p`.

The setup isn't synthetic. This is the literal subprocess call the script makes on every real commit in this repo:

```python
raw = subprocess.check_output(
    ["claude", "-p", "--safe-mode", SYSTEM + "\n\n" + diff],
    text=True,
    timeout=20,
    stderr=subprocess.PIPE,
    env=_claude_subprocess_env(),
).strip()
```

`SYSTEM` is a fixed instruction string ("Output ONLY the commit message... Follow Conventional Commits: type(scope): subject..."). `--safe-mode` disables CLAUDE.md/skills/plugins/hooks/MCP auto-discovery, so there's no project config quietly nudging the output between runs — this was fixed in a 2026-08-10 bug (a bare `claude -p` call was picking up this project's own routing rules for a one-line commit message that never calls a tool). The environment is scrubbed of `GITHUB_TOKEN`/`DEV_TO_API` but otherwise identical every time. The diff is a fixed string I wrote once and never touched again.

I ran that exact call 10 times, back to back, same process, same diff:

```
chore(quota): add retry config to quota check
chore(check_quota): add retry config for quota checks
chore(check_quota): add retry config variables for quota check
feat(scripts): add retry configuration to quota check
feat(scripts): add retry configuration for quota check
chore(scripts): add retry configuration to quota check
chore(quota): add retry config to quota check
chore(check_quota): add retry config variables to quota check
chore(check_quota): add retry config variables for quota check
chore(scripts): add retry config to quota check
```

Eight distinct strings out of ten runs. Only two exact repeats (run 1 matched run 7, run 3 matched run 9). Every run took 1.6–2.0 seconds, so this isn't a timeout-and-retry artifact — these are ten clean, complete, independently-generated answers to byte-identical input.

What's interesting isn't that the wording wobbles — nobody expects an LLM to pick the exact same synonym twice. It's that the parts of the output a Conventional Commit tool actually depends on wobbled too:

- **Type**: 8 runs said `chore`, 2 said `feat`. The diff adds three local variables (`max_retries`, `retry_delay`, `attempt`) to an existing function with no new capability exposed — "chore" is the more defensible read, and most runs landed there, but "feat" isn't an edge case the model stumbled into once. It showed up twice.
- **Scope**: `quota`, `check_quota`, and `scripts` each appeared at least twice. All three are reasonable; none is wrong. But if something downstream groups commits by `(scope)` — a changelog generator, a per-module release-notes script, a dashboard counting commits per subsystem — the exact same code change gets filed under three different buckets depending on which run happened to write the commit.
- **Wording**: "retry config," "retry configuration," "retry config variables" are the same fact stated three ways, and "to quota check" vs. "for quota check(s)" split roughly down the middle.

None of this breaks `git_commit.py` on its own — any single run produces a perfectly valid, readable Conventional Commit. The risk shows up one level up, in anything that treats the *type* and *scope* fields as structured data rather than prose. This repo doesn't currently have semver automation or a changelog generator reading commit types, so there's no live bug to report here — I checked, and `git log` in this repo is read by `check_key_facts.py` and a couple of other scripts, but nothing parses `type(scope):` out of a subject line programmatically yet. That's the honest caveat: this is a measured property of the call, not a measured incident.

But it's exactly the property that matters if you're ever tempted to build that automation. "Use Conventional Commits so tooling can parse them" is a very common recommendation, and it's usually paired with a human writing the commit, where `chore` vs `feat` is a deliberate call the author makes once and defends if asked. Here, the "author" is a 1–2 second subprocess call that will give you a different deliberate-sounding call on the next run for no reason you can inspect from the outside. The commit message *looks* like a judgment. It's closer to a coin that landed on one particular face this time.

A couple of things I'd try before trusting type/scope output from a call like this in anything automated:

1. **Run it twice and diff the type field specifically**, not the whole string. If `type(scope)` matches across two independent calls, that's weak evidence the model actually converged on a category rather than picked one of several equally-plausible ones. In my 10 runs, two consecutive calls agreeing on *type* happened 8 times — but agreeing on type *and* scope happened only twice.
2. **Narrow the instruction's own ambiguity before blaming the model.** `SYSTEM` lists `feat` and `chore` as separate options with no disambiguating rule for "adds config constants to existing logic, changes no behavior" — that's a prompt gap I could close (e.g., "treat purely internal, unused-by-callers changes as chore, not feat"), not an LLM limitation. I didn't fix `git_commit.py`'s prompt as part of this — that's a separate, scoped change — but it's the more promising lever than hoping the model converges on its own.
3. **Don't average across runs and call it ground truth.** Majority vote on my 10 runs gives `chore(check_quota)`, which never actually appeared as a single output in all 10 runs. A voted-on answer can be a sentence nothing actually said.

The broader trending claim — same prompt, different answer, even for something that reads like a small deterministic choice — held up against a real call shape I could reproduce exactly, not just against someone else's benchmark screenshot. What it means for any one pipeline depends entirely on whether something downstream treats the model's categorical output as structured fact. Mine doesn't, yet. If yours does, it's worth running the same ten-call test against your own exact subprocess call before trusting the field names it hands back.
