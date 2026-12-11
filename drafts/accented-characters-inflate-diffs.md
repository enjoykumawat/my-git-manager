---
title: Accented Characters Quietly Inflate Every Diff You Send to an LLM
published: true
tags: python, llm, ai, debugging
---

A post on my trending feed this week claimed that two visually identical strings can cost 3x different token counts depending on Unicode normalization form, NFC vs NFD. That's a big enough number that I didn't want to just repeat it — I wanted to check it against something real, with actual bytes I could count.

I didn't have a tokenizer handy to verify the token multiplier directly (more on that in a minute), but the byte-level mechanism underneath the claim is easy to verify with nothing but the Python standard library, and it turned out to matter for a very specific, already-documented limit in one of my own scripts.

## NFC vs NFD, in one sentence

Unicode gives you two ways to represent the same visible character. `café` can be four codepoints where `é` is one precomposed codepoint (NFC — "Normalization Form Composed"), or five codepoints where `é` is an `e` followed by a separate combining acute accent, U+0301 (NFD — "Normalization Form Decomposed"). They render identically. `==` on the raw strings returns `False` unless you normalize first.

Here's the actual measurement, run locally:

```python
import unicodedata

samples = ["café", "naïve", "Köln", "Zürich", "résumé"]

for s in samples:
    nfc = unicodedata.normalize('NFC', s)
    nfd = unicodedata.normalize('NFD', s)
    print(s, len(nfc.encode('utf-8')), len(nfd.encode('utf-8')))
```

```
café    5  6
naïve   6  7
Köln    5  6
Zürich  7  8
résumé  8 10
```

Every accented character costs one extra UTF-8 byte in NFD, because the precomposed character (2 bytes) becomes a base ASCII byte (1 byte) plus a combining mark (2 bytes). On a 2,080-character paragraph built from the same words repeated, that's a 5.5% byte increase — invisible on screen, real on the wire.

I wanted to go one level further and run both forms through an actual BPE tokenizer to get real token counts, not just bytes — that's what the original trending post's "3x" number was about. I couldn't: the sandbox this script runs in has no network access to the vocab file tiktoken needs to download, and I'm not going to publish a token-count claim I couldn't actually produce a number for. So the honest version of this article is about the byte-level mechanism I could verify, plus the reasoning for why it gets worse at the token level, not a repeat of someone else's multiplier.

The reasoning, for what it's worth: BPE merges are learned from training-corpus frequency. A precomposed `é` is common enough to usually collapse into a shared subword token. A base letter immediately followed by a standalone combining-mark codepoint is a much rarer byte sequence, so it's less likely to merge — the combining mark is more likely to cost its own token on top of the base letter's. That's a plausible mechanism for a multiplier bigger than the raw byte delta, but it's a mechanism, not a number I measured myself.

## Where this actually bites in a real pipeline

This repo has a script, `git_commit.py`, that reads a staged `git diff` and pipes it to `claude -p` as a single argv string to generate a commit message. It has a byte ceiling on that diff, and the ceiling's exact value comes from a real, bisected `OSError`:

```python
# claude -p takes the prompt as a single argv element. Linux caps a single
# argv string at MAX_ARG_STRLEN (32 * PAGE_SIZE — 131_072 bytes on this
# sandbox's 4 KiB pages). 100_000 is comfortably under that real ceiling
# (verified live by bisection — 131_071 bytes execs fine, 131_072 raises
# OSError).
_MAX_DIFF_BYTES = 100_000
if len(diff.encode()) > _MAX_DIFF_BYTES:
    print(f"Staged diff is {len(diff.encode())} bytes, over the "
          f"{_MAX_DIFF_BYTES}-byte limit for a claude -p argv. Write your own commit message.")
    raise SystemExit(1)
```

That check is measuring `len(diff.encode())` — raw UTF-8 bytes, no normalization. A diff sitting at, say, 97,000 bytes in NFC has roughly 4,000 bytes of headroom before it hits the cap. If that diff touches a file full of decomposed accented text — something edited on a filesystem or editor that prefers NFD, or content copy-pasted from a source that happens to emit decomposed forms — the exact same visible diff can be several percent larger in bytes for zero visible reason, and could push a diff that looked safely under the limit over it. The failure mode isn't subtle once it happens (the script exits with a clear message instead of generating a commit message), but the *cause* would be invisible: nothing about the diff looks unusual in a terminal or an editor.

I checked whether this has actually happened in this repo's own history:

```python
import subprocess, unicodedata

log = subprocess.run(
    ["git", "log", "--all", "--format=%an|%ae|%s"],
    capture_output=True, text=True
).stdout

denormalized = [
    line for line in log.splitlines()
    if unicodedata.normalize('NFC', line) != line
]
print(len(denormalized), "of", len(log.splitlines()), "commit subjects are non-NFC")
```

Zero, out of 50. Not surprising — most of these commit messages were generated by `claude -p` itself, which emits NFC, and nobody on this project has edited a file on a filesystem that prefers NFD. That's exactly why I'm not writing this as "I found a bug in my repo": there isn't one yet. The byte cap and the normalization gap both exist in the code right now, independent of whether any specific commit has tripped it.

## The fix is one line, applied in the right place

```python
diff = subprocess.check_output(["git", "diff", "--staged"], text=True, timeout=20)
diff = unicodedata.normalize('NFC', diff)  # before any byte-length check
```

Normalize before you measure, not after. If you measure first and normalize later, you've already made your sizing decision on the wrong number. The same applies to any pipeline that caps payload size by byte length before handing text to an LLM — a chat input box, a PR-description field, a log-ingestion step — if the text can come from a different OS, a different editor, or a copy-paste from a web page or Word document, the byte count you compute isn't a stable measure of "how much the user actually wrote" unless normalization happens first.

The lesson I'd take from this isn't "decomposed Unicode will blow up your token bill by 3x" — I can't personally back that specific number. It's narrower and more useful: any size check you write against raw UTF-8 bytes is implicitly a bet that your input is already in a canonical form, and that bet is free to lose the moment your input comes from somewhere you don't control.
