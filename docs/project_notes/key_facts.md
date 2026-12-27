# Key Facts

> **Security:** Never store actual secrets here. Reference where they live, not the values.

---

## Credentials (location only)

- **GITHUB_TOKEN** → `d:\codes\my_git_manger\.env` (protected by `.gitignore`)
- **DEV_TO_API** → same `.env` file
- Token scopes needed: `repo`, `user` — add `delete_repo` if repo deletion via API is required, add `workflow` if you'll ever push a branch that pulls in upstream `.github/workflows/*.yml` changes (fork OSS contributions) — see `bugs.md` 2026-06-23
- **No ANTHROPIC_API_KEY** — Claude calls go through `claude -p` subprocess (OAuth session)

## Usernames

- **GitHub:** `enjoykumawat` (no underscore)
- **DEV.to:** `enjoy_kumawat` (with underscore)
- **Twitter:** `enjoykumawat`
- **Profile README repo:** `enjoykumawat/enjoykumawat`

## Project Files

| File | Purpose |
|------|---------|
| `server.py` | Developer Presence MCP server (8 tools) |
| `git_commit.py` | Standalone CLI — reads staged diff, outputs Conventional Commit via `claude -p` |
| `reply_comments.py` | Lists unreplied+undrafted DEV.to comments as JSON (`pending`) |
| `drafts/comment_replies.md` | Drafted comment replies awaiting manual paste (id_code presence = drafted) |
| `article_draft.md` | Source for DEV.to article (published 2026-06-21) — `post_article.py`, the script that posted it, was removed 2026-07-16 as a superseded duplicate of `publish_devto.py` |
| `publish_devto.py` | Publishes a `drafts/<slug>.md` file (frontmatter + body) to DEV.to. Called directly by the scheduled publishing task's Step 4 — does not go through the MCP server's `create_article` tool |
| `scripts/sync-main.sh` | Fast-forwards a detached-HEAD session back onto `origin/main`; safe to run unconditionally at the start of any git-writing session (`bugs.md` 2026-07-18) |
| `hooks/prepare-commit-msg` | Git hook: captures `git_commit.py`'s output before writing it to the commit editor, so a failed AI call leaves git's own template alone instead of wiping it (`bugs.md` 2026-07-23) |
| `scripts/check_key_facts.py` | Flags any top-level/`scripts/`/`hooks/` script not referenced anywhere in this table (added 2026-07-25), any table row naming a file that doesn't exist (added 2026-07-28), and — as of 2026-08-05 — any file-shaped reference in `decisions.md` that doesn't exist anywhere in the repo (`issues.md` deliberately excluded — append-only historical log, see ADR-005) |
| `scripts/list_all_published_titles.py` | Paginates `/api/articles/me/published` to print every title this account has ever published, not just the first `per_page` page — the scheduled publishing task's own Step 1 URL returns only the most recent page and Step 2 treats it as "the full list" (`bugs.md` 2026-08-04) |
| `scripts/score_published.py` | Scores this account's own published articles per tag with the same `reactions + 3*comments` formula Step 2 uses on trending posts, ranked by mean (not total) score — built for the per-category tracking gap flagged 2026-08-11 and left unbuilt until 2026-08-14 |
| `scripts/check_quota.py` | Counts today's (UTC) published articles for the scheduled publishing task's Step 1 and exits nonzero at the 5/day cap. Reuses `list_all_published_titles.all_published_titles()` (same `User-Agent`, same pagination) instead of a fresh ad-hoc script — the `bugs.md` 2026-07-25 "dev.to 403s any UA containing 'urllib'" fix had been re-diagnosed by a brand-new one-off quota-check script in at least 26 separate run log entries before this script existed (2026-11-29) |
| `scripts/score_trending.py` | Fetches Step 2's six watched tags (`top=7`), drops this account's own posts, dedupes by post id, scores the rest by `reactions + 3*comments`, prints the ranked list. Same formula `score_published.py` already uses on this account's own articles, applied to the other half of Step 2 that had never been pulled out of the model's own in-context reasoning (2026-11-30, second run) |
| `scripts/check_title_structure.py` | Classifies a title into one of 13 regex-ordered grammatical shape buckets and checks a candidate title's shape against both the last-10-published window (hard rule 2's actual check) and the full published history (which nothing checked before this script existed). `--report` prints the shape distribution across the account's full history; `--selftest` covers the classifier and the window-vs-full-history distinction. Built 2026-12-07 to close an open gap named but not shipped in the 2026-12-03 log entry |
| `scripts/install-hooks.sh` | Copies `hooks/*` into `.git/hooks/` for the current clone — `hooks/` alone has no effect on git; `core.hooksPath`/`.git/hooks/` are machine-local and don't survive a fresh clone or container checkout. Run once per fresh clone/container before relying on `hooks/prepare-commit-msg` (`bugs.md` 2026-07-26) |
| `scripts/devto_fetch.py` | Shared `walk_published(key, per_page=30)` generator for the `/articles/me/published` page-walk — by 2026-12-02 this loop had been independently rewritten four times (`publish_devto.py`, `server.py`, `list_all_published_titles.py`, `score_published.py`). `list_all_published_titles.py`/`score_published.py` now call it; `publish_devto.py`/`server.py` are deliberately not migrated yet — they're the live publish path, flagged as an open gap for a future run with room to test it end to end |
| `scripts/check_unresolved_gaps.py` | Parses `docs/project_notes/bugs.md` entries for open/not-fixed language, then checks whether a later entry's own title convention (`(flagged <date>, not shipped/fixed until now)`) traceably closes it. The checker proposed but never built in the 2026-11-07 log entry ("a `check_key_facts.py`-style checker for unflagged-as-closed entries") — built 2026-12-18 |
| `scripts/check_draft.py` | Validates a `drafts/<slug>.md` file against the scheduled publishing task's own Step 3 contract (exactly 4 tags, 800-1500 words, `published: true`, no body-leading H1) by calling `publish_devto.parse()` directly, before Step 4 calls `publish_devto.py` on it. Not wired into Step 4 (that step lives in the task prompt, not this repo); run by hand before each publish. Built 2026-12-19 — nothing checked this contract before |
| `scripts/check_log_completeness.py` | Sums every `### <date> - DEV.to: N article(s) published` header in `issues.md` (any trailing wording) and compares it to the DEV.to API's live published-article count via `devto_fetch.walk_published`. Nothing had ever checked the log against the system of record instead of rereading it for internal consistency. Built 2026-12-27 after finding the 2026-12-26 second run had no header at all; found a 12-article gap (297 live vs 285 claimed) across the full history. Informational only — no exit code tied to a threshold, since there was no prior baseline to enforce |
| `requirements.txt` | Only dep: `mcp[cli]` |
| `.env` | API keys — never committed |

## MCP Server Tools

**GitHub:** `get_github_profile`, `list_repos`, `get_repo_stats`
**DEV.to:** `list_articles`, `create_article`, `update_article`, `get_article_stats`
**AI:** `generate_commit_message(diff: str)` — returns Conventional Commit via `claude -p`

## External APIs

- **GitHub REST API:** `https://api.github.com` — auth via `Authorization: token <GITHUB_TOKEN>`
- **DEV.to API:** `https://dev.to/api` — auth via `api-key` header
- **DEV.to API write limits (verified 2026-07-18):** cannot create comments (`POST /api/comments` → 404) and cannot create reactions as a normal user (`POST /api/reactions` → 401 even with valid key + Forem v1 Accept header). Comment replies must be pasted manually — hence the draft-only pipeline.
- **Comment `id_code`** = numeric comment id in base 26; comment URL is `https://dev.to/enjoy_kumawat/comment/<id_code>`

## Local-only files (never committed, on purpose)

- `logs/article_updates.jsonl` — `update_article`'s write-audit trail, written next to `server.py` on whichever machine runs the MCP server. Not in the Project Files table above because it doesn't exist until `update_article` is first called, and `scripts/check_key_facts.py`'s phantom-file check would flag a table row for a file that isn't on disk yet. `.gitignore`'d as `logs/`. See `decisions.md` ADR-006 for why this stays local instead of becoming a shared/committed log.

## Running the Server

```powershell
# Dev mode (with MCP Inspector)
mcp dev server.py

# Direct
python server.py
```

## Commit Conventions

- **No AI attribution** — never add `Co-Authored-By:` or any Claude/AI reference to commit messages. Enforced only by per-session/task prompt instructions in this environment — `~/.claude/CLAUDE.md` does not exist here, no `core.hooksPath` is set, and `scripts/check_key_facts.py` only checks repo-relative paths, so it cannot verify this claim.
- Use Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:` etc.

## Claude Desktop Config

```json
"developer-presence": {
  "command": "python",
  "args": ["d:/codes/my_git_manger/server.py"],
  "env": { "GITHUB_TOKEN": "...", "DEV_TO_API": "..." }
}
```
