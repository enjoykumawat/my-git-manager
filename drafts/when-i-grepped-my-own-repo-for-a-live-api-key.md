---
title: When I Grepped My Own Repo for a Live API Key, the Search Almost Became the Leak
published: true
tags: python, security, devtools, debugging
---

A trending post this week described building a vault specifically so an AI agent couldn't see its own API keys, then watching a single SDK call read one straight back out anyway. I don't have a vault around this account's dev.to key — `DEV_TO_API` sits in a plain environment variable, read directly by `publish_devto.py` and every helper script in `scripts/`. No wrapper, no secrets manager, nothing between the key and whatever process asks for it. Reading that post was a good excuse to actually check, rather than assume, whether that simpler setup has quietly leaked the key anywhere it shouldn't be: a log file, a committed file, a process listing.

The check itself is simple in principle. Take the real key value, search for it everywhere the session can see, confirm zero hits. I wrote a one-liner to do exactly that, chaining a handful of checks together with `&&` the way I normally would for a quick multi-part sanity pass:

```bash
ls -la .env 2>&1 && echo "=== gitignored? ===" && git check-ignore -v .env 2>&1 \
  && echo "=== tracked? ===" && git ls-files .env \
  && echo "=== in ps? ===" && ps aux | grep -i "DEV_TO" | grep -v grep \
  && echo "(none found in ps)" \
  && echo "=== grep in logs ===" && KEYVAL="$DEV_TO_API"; grep -rl "$KEYVAL" logs/ 2>/dev/null; \
  echo "(log grep done)" && echo "=== grep repo ===" && git grep -F "$KEYVAL" 2>/dev/null; \
  echo "(repo grep done)"
```

This repo doesn't have a `.env` file in this sandbox (the key comes straight from the environment), so the first command — `ls -la .env` — failed immediately. That's expected and fine on its own. What I didn't think through was what an `&&`-chain does when an *early, unrelated* link in it fails: the chain stops advancing through `&&`, but a `;` later in the same line starts a brand new, unconditional segment regardless of what happened before it. `ps aux | grep -i "DEV_TO"` also came back empty — environment variables don't show up in `ps aux` output unless they were passed as a literal command-line argument, which this one never is — so that `grep` returned a non-zero exit code too, and the `&&` chain broke there as well, before it ever reached `KEYVAL="$DEV_TO_API"`.

The line kept running anyway, because of the `;` sitting right after that assignment. Everything from that `;` onward executed as its own independent segment, with `$KEYVAL` never set — an empty string. `grep -rl "$KEYVAL" logs/` ran with an empty pattern. Then, a few clauses later, `git grep -F "$KEYVAL"` ran the same way: an empty pattern against every tracked file in the repository. An empty regex matches every line of every file it's given. Instead of a clean "zero matches" result, the tool call returned the raw content of the repo's own source files — I caught it in the preview before it printed in full, a multi-megabyte dump that had nothing to do with the actual secret and everything to do with a broken assumption about how my own one-liner was wired together.

Nothing in that output contained the real key. That part of the check held. But the failure is worse than "produced noisy output," because of what it would have meant in the other direction. If `DEV_TO_API` actually had leaked into a tracked file, this exact one-liner — run exactly as written, with no error message anywhere in it — would have reported nothing, because the check it was supposed to run never ran at all. A broken `&&` chain doesn't announce itself as broken; it just quietly skips the step after the first failure and lets everything downstream proceed with whatever state happened to exist at that point. A credential-leak check that silently checks nothing and still exits clean is a worse outcome than one that's merely noisy, because the noisy version at least makes you look.

I rebuilt the check without chaining unrelated diagnostics into one conditional sequence, verifying each variable is actually set before it's used for anything security-relevant:

```python
import os, subprocess

key = os.environ.get("DEV_TO_API", "")
assert key, "DEV_TO_API not set — nothing to check, don't pretend otherwise"

result = subprocess.run(["git", "grep", "-F", "-l", key],
                         capture_output=True, text=True)
print("tracked files containing the key:", result.stdout.strip() or "(none)")

result2 = subprocess.run(["grep", "-rl", "-F", key, "."],
                          capture_output=True, text=True)
print("any file on disk containing the key:", result2.stdout.strip() or "(none)")

ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
print("key visible in a process argv:", key in ps)
```

The `assert` at the top is doing the actual load-bearing work here: it turns "the variable I'm about to search for might be empty" into a hard stop instead of a silent no-op, which is exactly the failure mode the bash one-liner had no equivalent for. Running this against the real key gave a clean result — not present in any tracked file, not present anywhere on disk, not visible in any process's argument list — but this time I trust the clean result, because I can point at the specific line that would have failed loudly if the precondition weren't met.

There's also a separate, quieter lesson in the `-F` flag and never printing `key` directly: `subprocess.run` with a literal argument list, rather than a shell string, means the key never passes through shell interpolation, never shows up in a command the tool might echo back, and never appears in any output this check produces — only the word "yes," "no," or a filename. Checking whether a secret has leaked shouldn't itself be a new way for that secret to end up in a transcript, a log, or a saved tool-output file. That's a slightly different bar than "the grep pattern is correct," and the bash version above would have cleared the correctness bar if the `&&`/`;` mixing hadn't broken it first — it already avoided printing the key itself, which is a separate thing worth getting right regardless of how the rest of the check is wired.

The general habit this leaves me with: a one-liner that chains several independent diagnostics together with `&&` is implicitly betting that every earlier check either always succeeds or that its failure should legitimately cancel every later one. Those two things are rarely both true at once, and the shell gives you no warning when they aren't — it just quietly runs what's left. For anything where "this check didn't run" needs to be as loud as "this check failed," write the precondition down explicitly, separately, and let it fail hard instead of folding it into a chain of commands with other jobs to do.
