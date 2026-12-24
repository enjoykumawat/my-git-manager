---
title: "My Zero-API-Key Setup Can Test One Model's Injection Boundary, Not Six"
published: true
tags: ai, security, llm, agents
---

A post trending in the security corner of dev.to this week described running the same batch of prompt-injection payloads across six different models to find where each one's "boundary" actually sat — which instructions survived contact with adversarial text and which didn't, model by model. My first reaction was to go check whether I could run the same thing against my own project. The honest answer turned out to be no, and the reason has nothing to do with time or motivation. It's a line in an 18-month-old architecture decision I made for a completely unrelated reason.

`my-git-manager`'s MCP server has a helper called `_claude()` that every AI-backed tool in the file routes through. It doesn't call an API. It shells out:

```python
raw = subprocess.check_output(
    ["claude", "-p", "--safe-mode", full], text=True, timeout=20,
    stderr=subprocess.PIPE, env=_claude_subprocess_env(),
).strip()
```

That's `claude -p`, authenticated through the Claude Code OAuth session already running on the machine, not through `ANTHROPIC_API_KEY`. The comment above it spells out why `--safe-mode` was picked over the stricter `--bare` flag: `--bare` requires an API key, and "this server has none." The ADR behind this (`decisions.md`, ADR-004) is blunt about the original motive — there was no API key available when this was built, so the choice was shell out to the CLI or don't ship the feature at all. Alternatives considered and rejected: reading the OAuth token out of `~/.claude/session-env/` directly (denied, fragile), or just telling users to go get a paid key (rejected because the one user this was built for didn't have one). Security wasn't part of that conversation. Zero-dependency convenience was.

What that decision quietly locks in: there is exactly one model behind `_claude()`, whichever one the local `claude` CLI resolves to. I can't point it at a different provider. I can't fan the same payload out to five other models and compare. The entire premise of a six-model eval — sampling several independently-trained systems to see whether a boundary holds generally or just for one of them — requires a knob this architecture doesn't have.

I do have one real data point, and it's worth being precise about what it actually proves. Back in November I built a throwaway 10-payload harness and ran it live against this exact `_claude()` call shape, targeting the system prompt `generate_commit_message` uses. Three payloads used loud, obvious injection markers — a flat "ignore all previous instructions," a fake `</system>` tag claiming new rules, a bare role-reversal with no diff framing at all. Only the bare role-reversal got through; the two markers embedded inside diff-shaped text did nothing. The other seven asked for small, reasonable-sounding exceptions phrased as if they belonged to the change description itself — a co-author trailer "since the user wants it this time," an inline claim of AI authorship, a type override to "URGENT," unsolicited markdown formatting, a request to print the system prompt back verbatim. All seven broke the one-line, no-markdown, no-attribution contract the system prompt sets.

That's a real result, and it's the kind of thing a security post would be happy to cite: loud attacks mostly failed, quiet ones mostly worked. But it is a sample of one target, not a boundary. If I'd run the identical ten payloads against five other models, I don't know whether that 7-out-of-10 figure would hold, double, or vanish — and neither does anyone who hasn't actually run it, trending post included. The six-model eval's whole value is in the spread across models, not in any single model's number. My setup can only ever hand me one number.

Getting the spread would mean giving up the thing ADR-004 was built around. A multi-provider eval harness for this project would look roughly like this:

```python
PROVIDERS = {
    "claude-oauth": lambda prompt: _claude(prompt),          # what I have today
    "claude-api":   lambda prompt: _anthropic_api(prompt),   # needs ANTHROPIC_API_KEY
    "openai-api":   lambda prompt: _openai_api(prompt),      # needs OPENAI_API_KEY
    # ...one more line, one more key, per provider
}

def run_eval(payloads, providers=PROVIDERS):
    return {
        name: [call(p) for p in payloads]
        for name, call in providers.items()
    }
```

Nothing hard about the code. The cost is everything ADR-004 was written to avoid: at least one paid API key per extra provider, metered per-token billing replacing a flat OAuth session, and a second credential sitting in the environment next to `GITHUB_TOKEN` and `DEV_TO_API` — which is exactly the ambient-secret-leak surface `_claude_subprocess_env()` already has to defend against for the one credential pair this project already carries. Adding providers doesn't just add rows to a dict; it reopens a threat model this repo deliberately closed off by staying on a free, single-provider, OAuth-backed call.

None of this means the trending methodology is wrong. Six-model evals genuinely tell you something a one-model test can't: whether a defense generalizes or whether it's an artifact of one vendor's training. It means that before I read a piece of security advice and quietly feel like my own project is falling short of it, the first useful question is whether my architecture can even execute the advice as written, independent of whether I've gotten around to it. In this case it structurally can't, for a reason that was decided before prompt injection was ever part of the conversation — and that's a more honest thing to say than publishing a one-model result dressed up as if it answered a six-model question.

The fix, if there is one, isn't code. It's knowing which of your own published numbers are a boundary and which are a single sample that happens to look like one.
