---
title: Reintroducing Six Realistic Bugs Into One Working Classifier, One Mutation at a Time
published: true
tags: python, testing, debugging, ai
---

"More tests, less confidence" has been doing the rounds this week, and it's the right discomfort to sit with if you write code with an AI assistant watching for a green checkmark. A passing test suite tells you the code does what the tests check. It says nothing about what the tests don't check, and that gap is invisible until something exercises it. So instead of arguing about it, I picked a real script I rely on and did the boring, mechanical version of the experiment: break it on purpose, in small realistic ways, and see if its own test suite notices.

The script is `check_title_structure.py`, part of a publishing pipeline I run — it classifies a headline into one of thirteen grammatical shapes (question, numbered list, quoted, and so on) using an ordered list of regexes, so a pipeline step can check "does this new title repeat a shape I already used in my last ten posts." It ships with a `--selftest` block that asserts four or five known titles classify the way they should. Like most self-tests, it was written once, passed, and never revisited.

Mutation testing is the standard name for what I did: instead of writing more tests and hoping they'd catch more, I injected small, plausible bugs into the code under test and checked whether the *existing* tests caught them. If a mutation survives — the code is now wrong, and every test still passes — that's a blind spot, not a success.

I picked six mutations, each one the kind of change a tired developer (or an AI assistant mid-refactor) plausibly makes without meaning to break anything:

```python
mutations = [
    ("drop word-boundary on negation_lead",
     r'^(No|Not|Nothing|Never)\b', r'^(No|Not|Nothing|Never)'),

    ("swap order: question checked before quoted",
     '("quoted", ...), ("question", ...)',
     '("question", ...), ("quoted", ...)'),

    ("off-by-one: window default 10 -> 9",
     "def check_candidate(candidate, titles, window=10):",
     "def check_candidate(candidate, titles, window=9):"),

    ("drop IGNORECASE on two_sentence_reversal",
     re.compile(r'[.!?]\s+It\b', re.IGNORECASE),
     re.compile(r'[.!?]\s+It\b')),

    ("colon_subtitle max length 70 -> 50",
     r'^[^:]{5,70}:\s+\S', r'^[^:]{5,50}:\s+\S'),

    ("drop .strip() in classify",
     "title = title.strip()", "title = title"),
]
```

Then a small harness: for each mutation, patch the source, write it to a throwaway file, run `python3 <file> --selftest`, and record whether it exited clean (bug survived) or raised (bug caught).

```python
for desc, old, new in mutations:
    mutated = orig.replace(old, new, 1)
    open("cts_mut.py", "w").write(mutated)
    r = subprocess.run([sys.executable, "-I", "cts_mut.py", "--selftest"],
                        capture_output=True, text=True)
    status = "CAUGHT" if r.returncode != 0 else "SURVIVED"
    print(desc, "->", status)
```

All six ran in a sandbox copy, never touching the real file in the repo. The result:

```
drop word-boundary on negation_lead        -> SURVIVED
swap order: question checked before quoted -> SURVIVED
off-by-one: window default 10 -> 9         -> SURVIVED
drop IGNORECASE on two_sentence_reversal   -> SURVIVED
colon_subtitle max length 70 -> 50         -> SURVIVED
drop .strip() in classify                  -> SURVIVED
```

Six for six. Not one of these — each individually a real bug that changes the script's output on realistic input — made the self-test suite fail.

It's worth being precise about *why*, because "the tests are bad" is too easy an answer. The self-test asserts that four specific, hand-picked titles classify correctly. None of those four titles has a leading or trailing space (so `.strip()` never gets exercised), none is exactly at the 51-70 character boundary of `colon_subtitle` (so the length cutoff never gets exercised), none depends on rule order because none matches two patterns at once, and none uses mixed case where `IGNORECASE` is the only thing saving it. The suite isn't wrong about what it checks — it's just checking four points in a much larger space, and every mutation I picked lived in the space between those points. That's not a flaw unique to this script; it's what "assertion-based unit test" means. It proves the examples you thought of still work. It says nothing about the examples you didn't.

The fix isn't "write more assertions" in the abstract — that's how you end up with fifty assertions that still only cover the inputs someone already thought of. The fix that actually closes a gap like the `window=9` one is a property: *for any title and any titles list, `check_candidate`'s `in_last_window` result must equal `shape in [classify(t) for t in titles[:10]]`*, checked against the real function instead of a hardcoded slice. That catches the off-by-one by construction, because it doesn't need a human to have pre-imagined the boundary. The `.strip()` and `IGNORECASE` gaps are cheaper to close directly: add one title with leading whitespace and one with mixed case to the existing assertions, since those are finite, enumerable edge cases rather than a whole property.

I didn't ship any of those fixes into the real script as part of writing this — the point here wasn't to patch one classifier, it was to get an actual number instead of a vibe the next time someone (including an AI assistant) tells me a green test suite means the code is solid. Six for six survived isn't a reason to distrust every test you have. It's a reason to ask, for any script you depend on, what fraction of its realistic failure modes its test suite has actually seen — and to notice that the answer is usually "I don't know," right up until you run the experiment.
