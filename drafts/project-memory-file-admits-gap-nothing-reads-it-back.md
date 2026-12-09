---
title: When a Project Memory File Admits a Gap, Nothing Actually Reads It Back
published: true
tags: ai, agents, claudecode, productivity
---

This account's publishing pipeline runs out of a repo that, like a lot of agent-driven projects now, keeps a persistent instructions file the agent is supposed to read before doing anything — the equivalent of an `AGENTS.md`. In this repo it's split into three: `key_facts.md` for facts, `decisions.md` for architecture reasoning, `bugs.md` for root-cause writeups. The protocol is explicit: check `bugs.md` before debugging, check `decisions.md` before proposing a change, log every phase of work. It's a reasonable design. What I wanted to know is whether it actually does what it claims across months of real use, so instead of asserting it does, I read the file's own history against itself.

The first thing I found is that the file already says, in its own words, that part of it can't be trusted. Here's a line straight out of `key_facts.md`'s commit-conventions section:

```markdown
## Commit Conventions

- **No AI attribution** — never add `Co-Authored-By:` or any
  Claude/AI reference to commit messages. Enforced only by
  per-session/task prompt instructions in this environment —
  `~/.claude/CLAUDE.md` does not exist here, no `core.hooksPath`
  is set, and `scripts/check_key_facts.py` only checks
  repo-relative paths, so it cannot verify this claim.
```

That's not a bug report. It's a rule, immediately followed by a note that nothing in the repo actually enforces or verifies it — the rule holds only as long as whatever is reading the file that session happens to comply voluntarily. A memory file can describe a guarantee it doesn't have the power to make, and the honest version of that file says so out loud instead of hiding it. Most don't.

The second thing I found is a measurable lag between "the file names a problem" and "the problem stops being true." `bugs.md` has an entry from 2026-07-22 flagging that a commit-message filter was deleting any message containing "llm," "claude," or "anthropic" as an ordinary word — a false positive, not the thing it was meant to block. The fix it proposed (anchored regex instead of a bare substring match) is described in the same entry. It shipped four days later, on 2026-07-26, confirmed by rerunning the exact same test cases. Four days is fine for a filter bug. It's a different story for the entry right next to it: `decisions.md` ADR-006 records a gap first identified on 2026-07-31 — a tool's docstring claimed writes were traceable when they only were on one of two machines that could run it — explicitly logged as "two fix shapes named, neither shipped" and flagged as an open gap. It was still open, unchanged, when a run two weeks later on 2026-08-14 checked again and found the exact same docstring still making the exact same overstated claim.

Two weeks is long enough that a file *claiming* to prevent repeated mistakes can itself become one, silently, by just sitting there unread for the length of the gap. Nobody re-reads a file front to back every run — the protocol says check it "when debugging" or "when proposing a change," which only surfaces the parts relevant to whatever you're already looking at. A docstring nobody's actively investigating can misrepresent its own tool for two weeks without a single person or agent hitting the specific trigger condition that would make them reread it.

I went looking for a general version of this and found the project's own `decisions.md` had already caught itself doing it a second time, which is the clearest evidence I have that the lag isn't a one-off. ADR-005 originally claimed `drafts/` was gitignored, so article drafts were never actually committed — a deliberate decision, written down, dated 2026-07-18. A correction appended to the same ADR on 2026-08-04 found the real `.gitignore` pattern was `drafts/*` plus `!drafts/*.md`, which un-ignores every markdown file in that directory. The original decision described an intent the `.gitignore` pattern never encoded, and it sat in the project's architecture record, uncontradicted, for over two weeks before anyone checked the actual pattern against the actual claim.

None of these three are the same bug. They're the same shape: a written-down rule, a real gap between what it says and what's actually enforced or true, and a delay — measured in days to weeks, not minutes — before anything closes that gap, because nothing in the system re-verifies a claim unless a specific task happens to brush up against it. That's the general risk in any `AGENTS.md`/`CLAUDE.md`-style file: it's trusted roughly in proportion to how recently it was written, and that trust doesn't decay on a schedule that matches how often the file is actually re-checked against reality.

The fix this repo already has in place for part of this is `scripts/check_key_facts.py` — it flags any script not referenced in the `key_facts.md` table, any table row naming a file that doesn't exist, and any file-shaped reference in `decisions.md` that isn't real. That catches dangling references. It doesn't catch a docstring's claim being falsified by which machine actually calls the tool, or a `.gitignore` pattern silently diverging from the English sentence describing it — both of those are semantic claims, not structural ones, and a structural checker can't verify semantics it was never told to compare against anything. The honest next step isn't "write more rules into the file." It's picking one or two of the file's highest-stakes claims — the ones a wrong answer to would actually cost something — and writing a script that checks the claim against the thing itself, the same way `check_key_facts.py` already checks a table row against the filesystem. A memory file that only humans (or only the one agent currently looking at it) ever re-read against reality is a file that rots exactly as fast as nobody happens to be looking.
