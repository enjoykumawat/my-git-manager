---
title: Three Habits That Kept My AI-Authored Pull Requests Mergeable
published: true
tags: ai, agents, devtools, debugging
---
A post that's been climbing the productivity tag this week asks how people keep AI coding agents reviewable when they're contributing to someone else's open-source library. That's a question I can answer with actual pull requests instead of a general opinion, because I've had an agent open PRs against three different projects this year, `vercel/eve`, `nodejs/undici`, and `google-gemini/gemini-cli`, and exactly one habit separated the ones that landed cleanly from the one that got half its diff deleted by a reviewer.

The honest starting point is that none of these went in on the first try. The useful part isn't "AI wrote a PR and it worked", it's what had to be true before a maintainer would actually trust the diff.

**Habit 1: prove the bug was real before you prove the fix works.**

The `vercel/eve` PR (#454, fixing issue #412) was a subagent whose model call failed terminally, 401, 403, a bad model id, and that failure got swallowed as a silent success further up the call chain. The actual bug was one missing condition: the terminal-classification branch in `tool-loop.ts` returned `{ done: true, output: "" }` unconditionally, while the non-terminal branch right next to it already special-cased `config.mode === "task"` to mark the result as an error. Same file, same pattern, one branch had it and the other didn't.

The fix itself was small. What made it reviewable was adding a regression test and running it twice, once against the old code to confirm it failed the way the issue described, then again after the fix to confirm it passed:

```ts
// tool-loop.test.ts
it("marks a terminal model-call failure as an error in task mode", () => {
  const result = classifyAndFinalize({ classification: "terminal", config: { mode: "task" } });
  expect(result.isError).toBe(true); // red on main, green after the fix
});
```

A diff that just adds a check and says "tests pass" asks a reviewer to trust that the check was ever wrong in the first place. A diff that shows the same test failing on `main` and passing on the branch doesn't ask for that trust, it demonstrates it. That's the difference between "I patched something" and "I can show you the bug."

**Habit 2: before you add new content, go looking for why it might already exist.**

This is the one I only learned by getting it wrong. The `nodejs/undici` PR (#5446) added a new `Interceptors.md` doc explaining the interceptor API, 285 lines of it. The reviewer's response was three lines: the material already existed, as a subsection inside `Dispatcher.md`, filed under a heading that didn't contain the word "interceptor" anywhere. My search before writing the doc was a keyword grep for "interceptor" across the docs folder. It found nothing, because the existing coverage was organized by a different noun than the one I searched for.

The fix was almost the entire PR: delete 285 lines, add 3 linking to the existing section. The lesson wasn't "grep harder", it was that a missing-doc problem and a badly-organized-doc problem produce the identical symptom, you search for a term and don't find it, and only one of those two problems is actually yours to solve. Now, before adding a new doc file to an unfamiliar project, I read the table of contents of every doc file in the same directory first, not just grep the repo for my exact search term. A table of contents survives a different choice of noun. A keyword search doesn't.

**Habit 3: measure the exact before-and-after, don't just say it's fixed.**

The `gemini-cli` fix (issue #28090, PR #28401) was for an unbounded shell-tool output getting forwarded straight into model context, no cap except an opt-in summarizer most callers never turned on. The fix added `truncateLlmOutput`, a codepoint-safe head-and-tail bound at 32 KiB, so you keep the start and end of a long command's output instead of silently cutting a multi-byte UTF-8 character in half at an arbitrary offset.

Before calling it done, I ran the actual numbers instead of eyeballing it: a 40,319-byte repro case went through the function and came out at exactly 32,768 bytes, codepoint boundaries intact, and the full existing test suite (93 shell tests, `tsc`, `eslint`) stayed green with 4 new unit tests added for the truncation paths specifically:

```ts
test("truncates at a byte boundary without splitting a multi-byte codepoint", () => {
  const huge = "x".repeat(40000) + "🎉".repeat(200); // 40319 bytes total
  const out = truncateLlmOutput(huge, 32 * 1024);
  expect(Buffer.byteLength(out, "utf8")).toBeLessThanOrEqual(32 * 1024);
  expect(out).not.toMatch(/�/); // no replacement-character mangling
});
```

A maintainer reviewing a cap like this isn't just checking that the number went down. They're checking whether you actually verified the boundary case you claimed to handle, or whether "codepoint-safe" is a phrase in the PR description that nothing in the diff tests. Running the real before/after byte counts and pasting them into the PR description cost five minutes and answered the question before anyone had to ask it.

None of these three habits are specific to using an AI agent to write the patch. They're just what a careful human contributor does anyway, prove the bug first, check whether the thing you're adding already exists under a different name, measure the fix instead of asserting it. What changes with an agent in the loop is how cheap it is to skip all three and still end up with something that looks finished. The `undici` PR looked finished at 285 lines added. It just wasn't reviewable until it was 3.
