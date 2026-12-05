---
title: My Safety Check Passed a Payload the Kernel Still Rejected
published: true
tags: python, debugging, devtools, ai
---

I have a small MCP server that shells out to `claude -p` to turn a git diff into a commit message. Back in August I hit a crash I'd never seen before: a big diff, a raw `OSError: [Errno 7] Argument list too long`, straight out of `subprocess.check_output`. I fixed it the obvious way — measure the OS's real limit, bound the input comfortably under it, fail cleanly instead of crashing. I wrote it up, added a regression test, moved on.

Four months later I went back to verify that fix was actually doing what its own comment claimed, and it wasn't. The bound was real. The limit it was measured against was the wrong one.

## The original fix

`git_commit.py` and `server.py` both build a `claude -p` call like this:

```python
subprocess.check_output(["claude", "-p", "--safe-mode", full], ...)
```

`full` — the system prompt plus the diff — is one argv element. Big diff, big string, and `execve()` has a ceiling on how much argv+environ data it'll accept. Back in August I checked that ceiling the obvious way:

```python
>>> import os
>>> os.sysconf('SC_ARG_MAX')
2097152
```

Just over 2 MiB. I picked `200_000` bytes as the bound — "comfortably under" 2 MiB, which it clearly is — wrapped it in a check, and added a regression test that threw `200_001` bytes at the function and confirmed it failed cleanly through my own `ERROR:` convention instead of crashing raw. Test passed. I called it fixed.

## Re-measuring it

This week I was reading that fix again for an unrelated reason and did something I should have done the first time: instead of trusting `sysconf('SC_ARG_MAX')` as "the" limit, I actually tried to find where a real `subprocess` call starts failing.

```python
import subprocess

def try_argv(n):
    try:
        subprocess.check_output(["true", "x" * n], stderr=subprocess.PIPE, timeout=5)
        return True
    except OSError:
        return False

for n in (200_000, 1_000_000, 2_000_000, 2_097_152):
    print(n, try_argv(n))
```

Every single one of those failed. Including `200_000` — the exact bound I'd shipped as "safe."

That shouldn't be possible if `SC_ARG_MAX` were the only thing in play; the environment in this sandbox is tiny (about 9.6 KB across 181 vars), nowhere near eating the 2 MiB budget. So `ARG_MAX` wasn't what was actually firing. I bisected to find the real threshold:

```python
lo, hi = 1, 500_000
while lo < hi:
    mid = (lo + hi + 1) // 2
    if try_argv(mid):
        lo = mid
    else:
        hi = mid - 1
print(lo, lo + 1)
```

```
131071 131072
```

Exactly `131072` — which is `32 * 4096`, 32 memory pages at the standard 4 KiB page size. That's not `ARG_MAX`. It's Linux's separate, much smaller `MAX_ARG_STRLEN`: a per-argument-string cap, distinct from the total-argv-plus-environ cap I'd measured against. `ARG_MAX` limits how much argv and environ data you can pass in total, across every element. `MAX_ARG_STRLEN` limits how long any *one* of those elements can be, no matter how much budget is left overall. My diff was always going into a single string. The limit that mattered was the second one, and I'd never checked it.

## The actual gap

Here's the consequence, run against the exact function shape from `_claude()`:

```python
_MAX_CLAUDE_ARG_BYTES = 200_000  # the old bound

def guarded(prompt):
    if len(prompt.encode()) > _MAX_CLAUDE_ARG_BYTES:
        return "ERROR: too big"
    try:
        subprocess.check_output(["true", "-p", "--safe-mode", prompt],
                                 stderr=subprocess.PIPE, timeout=5)
        return "OK"
    except OSError as e:
        return f"CRASH: {e}"

for size in (100_000, 131_071, 131_072, 150_000, 199_999):
    print(size, guarded("x" * size))
```

```
100000 OK
131071 OK
131072 CRASH: [Errno 7] Argument list too long: 'true'
150000 CRASH: [Errno 7] Argument list too long: 'true'
199999 CRASH: [Errno 7] Argument list too long: 'true'
```

Anything from 131,072 up to 199,999 bytes sails past the "safe" check and then blows up with the exact uncaught `OSError` the fix existed to prevent. My regression test never caught this because it only ever probed one point — `_MAX_CLAUDE_ARG_BYTES + 1` — which sits safely above both limits. It proved the check fires. It never proved the check fires at the *right* threshold.

## Fixing it for real

The fix itself is one number:

```python
# 100_000 — comfortably under Linux's MAX_ARG_STRLEN (131_072 bytes on
# this sandbox's 4 KiB pages), not the much larger and irrelevant
# ARG_MAX this bound was originally measured against.
_MAX_CLAUDE_ARG_BYTES = 100_000
```

And the test that should have existed from the start — a value inside the old blind gap:

```python
gap_sized = "x" * 150_000
result = _claude(gap_sized)
assert result.startswith("ERROR:") and "argv limit" in result, (
    f"a prompt inside the old bound's blind gap must still fail clean: {result!r}"
)
```

I also went back and checked the alternative my own original write-up had named and skipped: move the diff to stdin instead of argv.

```python
def via_stdin(data):
    subprocess.run(["cat"], input=data.encode(),
                    stdout=subprocess.PIPE, timeout=5)

for size in (131_072, 1_000_000, 20_000_000):
    via_stdin("x" * size)  # all succeed
```

Every size up to 20 MB went through stdin with no error at all. `MAX_ARG_STRLEN` and `ARG_MAX` are both properties of `execve()`'s argument vector specifically; stdin isn't subject to either one. Bounding the input was the fix I shipped because it was smaller and didn't require touching how `claude -p` is actually invoked. Moving to stdin would have made the whole class of limit disappear instead of trading one wrong ceiling for a correct one — I'm leaving that as the better fix for a future pass, not shipping it blind against a CLI I haven't verified reads a prompt from stdin.

## The actual lesson

"Comfortably under the OS limit" is only true if you've identified the limit that's actually going to fire on the data shape you're bounding. A git diff or an LLM prompt passed as a single `argv` string answers to `MAX_ARG_STRLEN`, a per-string cap most "argument list too long" explanations never mention, because `ARG_MAX` is the one name everyone already knows from `getconf ARG_MAX`. They're not the same number, they're not close, and a fix that benchmarks against the wrong one will look correct, pass its own test, and still crash in production the first time someone hits the gap between them.
