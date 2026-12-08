# CLAUDE.md — free-workers

> **Re-read this file and `docs/project-guide.md` at the start of every
> session, and immediately after any context compaction.**

---

## 1. Project Overview

Free Workers lets Claude hand well-defined, low-risk work to free-tier AI APIs
and free CLI agents, and to the local Ollama model, so Claude spends fewer
tokens on routine work. Claude stays in charge: it writes the task, checks the
result, and decides what is kept.

**Hard constraint: this project must never cost money.** Only free accounts and
free quotas are used. No payment method is ever attached to any account.

The full plan and provider details are in `docs/free-workers-plan.md`.

---

## 2. Current Status

**What works:** Stages 1–13 + Stage 0 (pre-flight) + bench Stages 1–7 infrastructure + Stages 22–26 complete (2026-12-08). 453/453 tests pass.
- `fw providers`, `fw status`, `fw run`, `fw review`, `fw apply`, `fw discard`, `fw verify`, `fw report`, `fw prompts`, `fw dashboard`, `fw install-desktop`, `fw bench`
- `ApiClient` (httpx, retry/backoff), `QuotaTracker` (SQLite, 90% safety margin)
- Router with secret scan, privacy gates, quota gates; CLI providers always included (no allow_scarce gate)
- `"only"` field in task schema: pins exactly one provider, no fallback
- File-content secret scan in `run_task` (before any provider call)
- CLI agents run in a throwaway temp dir (`cwd=tmpdir`) — cannot read repo files or `.env`
- `summarise`/`alternatives` now return text output to `state/outputs/<run_id>.txt`; `fw review` displays it
- `fw bench <case_id> --providers a,b`: runs `bench/cases/<case_id>/case.json`, saves to `bench/results/`; also `--stage <prefix>` and `--all` to batch-run cases; quota counted against production `state/usage.db` (real limits apply)
- `cli_runner.py` for Copilot, Kiro, Grok, Codex (single-attempt, `stdin=DEVNULL`, isolated `cwd`)
- MCP server (`python -m fw.mcp_server`) with 5 tools: `fw_run`, `fw_status`, `fw_review`, `fw_apply`, `fw_discard`
- `fw verify` health-check probe (API + CLI); `fw report` aggregates run records (acceptance rate, tokens delegated, task type breakdown)
- `HealthTracker` circuit breaker: ban on AuthError/ModelError, cooldown on QuotaError/ConnectionError/ProviderError; MCP server uses a process-level singleton
- `fw dashboard` — HTML dashboard with Chart.js; 5th chart: acceptance by task type
- Smart routing: `_score_provider()` scores by quota headroom (0.7) + latency (0.3); `fw verify` saves `state/verify_cache.json`; `run_task` loads cache and passes to router
- `fw_discard`/`fw discard --reason` records why output was rejected; `fw prompts` groups discard reasons by task type for prompt improvement
- Task type analytics: `TaskTypeStats`, `by_task` in `ReportSummary`; `fw report` shows per-task acceptance rate table

**Observed worker acceptance rates (2026-12-06):**
- `docstrings`: 100% (1/1) — Groq, first-try, applied; tokens_out > tokens_in (expected — file grows with added docs)
- `update doc` (exploratory, pre-instrumentation): 0% (0/4) — all discarded, no reasons recorded
- **Stage 1 bench baseline (s1_docstrings, 2026-12-06):** 6/7 passed py_compile validation. Groq 2.2s, Gemini 2.5s, Cloudflare 7.1s, Kiro 10.9s, Copilot 13.3s, Grok 24.6s. local_ollama timed out.

---

## 3. Architecture

```
free-workers/
  config/
    providers.toml       # provider table (no secrets — keys in .env)
    policy.toml          # privacy defaults by path, command allow-list
  fw/
    __init__.py
    api_client.py        # OpenAI-compatible HTTP client (httpx)
    cli_runner.py        # runs allow-listed CLI agents in a git worktree
    router.py            # chooses provider by privacy, quota, health
    health.py            # circuit breaker, cooldowns, content validation
    quota.py             # usage counters per provider per window (SQLite)
    context.py           # optional read-only Librarian lookups
    tasks.py             # task templates
    validate.py          # allow-listed validation commands
    patches.py           # worktrees, diffs, apply, revert
    secrets_scan.py      # blocks prompts with keys or credentials
    verify.py            # fw verify — 10-token health check per API + CLI providers
    report.py            # fw report — acceptance rate, tokens, task type breakdown; fw prompts analysis
    dashboard.py         # fw dashboard — HTML dashboard (Chart.js, 5 charts); fw install-desktop
    cli.py               # fw run | review | apply | discard | status | verify | report | prompts | dashboard
    mcp_server.py        # optional — 5 tools max
    bench.py             # bench harness: run_case, run_stage, score_findings, score_quotes
  state/                 # gitignored
  tests/
  .env.example
```

**Default local model:** `llama3.1:8b` (shared with Librarian — take GPU lock first).

---

## 4. Build and Development Workflow

```bash
# Set up
python3.10 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"   # httpx, tomli, pytest, ruff

# Test
pytest

# Lint
ruff check fw/ tests/

# Run CLI
fw status
fw verify            # sends one tiny prompt to each enabled provider
fw run <request.json>
```

---

## 5. Key Files

| File | Purpose |
|---|---|
| `config/providers.toml` | Provider table: limits, privacy, billing guard |
| `config/policy.toml` | Privacy defaults by path, validation allow-list |
| `fw/router.py` | Picks provider; never crosses privacy levels; no paid fallback |
| `fw/quota.py` | SQLite counters; stops at 90% of each limit |
| `fw/health.py` | Circuit breaker; cooldown on 429; ban on 401/403 |
| `fw/secrets_scan.py` | Blocks any prompt containing key patterns |
| `docs/free-workers-plan.md` | Full plan, provider details, task templates, lessons |

---

## 6. Constraints and Engineering Notes

**Zero-cost rules (never break these):**
- Only providers with `billing = "none"` in config. The router refuses others.
- Never add a payment method, buy credits, enable pay-as-you-go, or start a paid trial.
- When quota is exhausted, stop and report — never fall back to a paid model.
- One account per provider. No key rotation across accounts.

**Privacy levels:** P0 (sensitive) → local only. P1 (private hobby) → local + groq + opt-out CLIs. P2 (public) → any usable provider. Default for unlabelled tasks: P0.

**Data rules:** Never put secrets in prompts, logs, or the repo. Keys in `.env` only. Secret scanner runs on every outgoing prompt.

**Safety rules:** Claude reviews all worker output. Workers never execute shell commands from model output. CLI agents run in a separate git worktree with scoped permissions — never `--yolo`, `--allow-all`, `--dangerously-skip-permissions`.

**GPU sharing with Librarian:** Take `~/.cache/llm-gpu.lock` before any local call. Use `llama3.1:8b` as default to avoid model eviction. Librarian indexing has priority.

---

## 7. Known Issues and TODOs

| Issue | Symptom | Status |
|---|---|---|
| Groq + OpenRouter + Cloudflare keys stored | — | In `.env` ✓ — rotate these keys; they were shared in a chat session |
| Codex disabled | Requires paid OPENAI_API_KEY | Re-enable only if a card-free free tier is confirmed |
| Grok CLI uses Cursor quota | The `grok` binary is Cursor's agent CLI, not a standalone xAI tool. Free tier exhausts after ~3–4 agent calls/session ("Get Cursor Pro" error). Training policy still unclear; keep at P2. | Treat as scarce: at most 1 bench stage per session. |
| Kiro training opt-out required | Trains on data by default | Go to Settings › User › Application › Telemetry; uncheck Data Sharing **before first use** |
| Copilot training opt-out required | Trains by default | Opt out in GitHub Settings › Copilot before first use |
| Copilot / Kiro quota unknown | Credit/AI-credit meter only | Observe meter after a few calls; limit to 1–2 runs per session until quota is characterised |
| Gemini trains on data | P2 only; human review | Only use for public content; `max_privacy = "P2"` enforced by router |
| SambaNova disabled | HTTP 402 — payment required | Not a free tier; re-enable only if card-free tier is confirmed |
| OpenRouter disabled | All :free models return null content | Re-enable when a working :free model is confirmed |

---

## 8. Using Free Workers

Use `fw_run` (MCP tool) or `fw run` (CLI) for small, single-file, checkable tasks. Never delegate design, multi-file changes, security code, or anything sensitive (P0).

**Decision flowchart:**

```
Is the task sensitive / P0 or P1? → do it yourself (local_ollama only for P0/P1)
Is the file > 100 lines?          → try once; discard if diff removes large sections
Does the task have "only"?        → that provider is used exclusively
Does the task have "prefer"?      → that list is used as ordered preference
Otherwise                         → task_routes default order applies (see table below)
```

**Default provider order by task type** (from bench results, 2026-12-08):

| Task type        | First choice    | Fallbacks                        | Notes                          |
|------------------|-----------------|----------------------------------|--------------------------------|
| `docstrings`     | gemini_free     | cloudflare, groq                 |                                |
| `rename`         | groq            | cloudflare, gemini_free          |                                |
| `type_hints`     | gemini_free     | cloudflare, groq                 |                                |
| `tests_draft`    | gemini_free     | groq, cloudflare                 |                                |
| `review`         | gemini_free     | cloudflare                       | groq fails on >100-line files  |
| `audit_checklist`| groq            | cloudflare, gemini_free          |                                |
| `extract_facts`  | gemini_free     | cloudflare                       | groq collapses newlines        |
| `log_summarise`  | groq            | cloudflare, gemini_free          |                                |
| `triage`         | cloudflare      | gemini_free, groq                |                                |
| `summarise`      | gemini_free     | groq, cloudflare                 |                                |
| `alternatives`   | groq            | gemini_free, cloudflare          |                                |
| `fix_defect`     | kiro_cli        | github_copilot_cli               | allow_scarce required          |
| `web_search`     | kiro_cli        | —                                | allow_scarce required; real-time web via kiro |

**Workflow:**
1. `fw_status` — check quota. If none left, do the task directly.
2. `fw_run(task_json)` — delegate. Router applies the table above automatically.
3. `fw_review(run_id)` — always read the diff before applying.
4. `fw_apply(run_id)` — apply only if the diff looks correct. Run tests after.
5. `fw_discard(run_id)` — discard if the output is wrong.

**Rules:**
- **File size guideline:** Gemini handles 165, 208, 424, 513, and 1181 lines cleanly (confirmed 2026-12-09) — the limit is **max_tokens, not context window**. Set `"max_tokens": 8000` for files up to ~500 lines, `16000` for larger. Groq truncates at ~80 lines regardless — only pin Groq on files <80 lines. The router warns at >1000 lines for all providers.
- Good targets: `docstrings` or `rename` on small code files (utils, single-purpose modules). Bad targets: docs, plans, large reference files.
- Always `fw_review` and check that the diff does not *remove* large sections — truncation looks like a large deletion, not an error.
- Text/JSON outputs (`summarise`, `web_search`, `audit_checklist`, `extract_facts`): review with `fw_review`, then `fw_accept` to resolve pending state.
- If a worker fails twice, do the task yourself. Do not retry further.
- Copilot and Kiro have unknown/limited quotas — limit to 1–2 runs per session until quota is characterised.
- After applying, run `librarian index free-workers` to refresh the index.
- Record discard reasons: `fw_discard(run_id, discard_reason="truncated — file too long")`. Patterns surface in `fw prompts`.
- CLI shorthand: `fw run docstrings fw/config.py` — no JSON file needed. Use `--only`, `--sensitivity`, `--instructions`, `--allow-scarce` flags.
- Do not commit unless asked.

---

## 9. Batch Work and Librarian Integration

**What free workers are good at in batch:**

Based on research into similar projects (LiteLLM, RouteLLM, freellmapi, BrokeCrew, GraphRAG), the tasks that survive provider variation and latency are:

| Batch pattern | Task type | Notes |
|---|---|---|
| Add docstrings to all undocumented functions in a module | `docstrings` | Loop over files <300 lines; commit whole module at once |
| Generate type hints across a utility package | `type_hints` | File-by-file; `pytest --tb=short` after each apply |
| Test scaffolding for untested modules | `tests_draft` | Accept if structure is right; fill in assertions manually |
| Security/quality pre-review of all changed files in a PR | `audit_checklist` | Run on each file, `fw_accept` to log findings; don't auto-apply |
| Extract key facts from every doc in a docs/ folder | `extract_facts` | JSON output per file; `fw_accept` after reviewing |
| Summarise rotating log files or changelogs | `log_summarise` / `summarise` | Good for daily digest; output to `state/outputs/` |
| Web research on a list of questions | `web_search` (kiro) | 1–2 searches per session (quota unknown); `--allow-scarce` required |

**Key principle from research:** Only re-process changed files. Run `git diff --name-only HEAD~1 -- '*.py'` to get the changed set, then loop over it. This amortizes quota over time — the winning pattern from every successful open-source code-indexer.

**Librarian integration:**

The Librarian project (`~/Documents/dev/Librarian/`) uses `OllamaClient` exclusively for per-file summarization in `librarian/summariser.py`. This ties up the local GPU during every index run. Possible free-worker integration points:

1. **Offload doc summarization**: `fw run summarise <doc_file>` for each doc in `docs/` during re-indexing. Gemini is faster than local Ollama for text; frees GPU for embedding generation.
2. **Pre-index docstring generation**: before indexing a new Python file, run `fw run docstrings <file>` to enrich the source with inline docs — improves embedding quality since undocumented code embeds poorly.
3. **Change-triggered summarization**: when `librarian index` detects a changed file (via git blob hash), call `fw run summarise <file>` instead of local Ollama. Store result in the index keyed to blob hash.
4. **Privacy**: Librarian indexes your own private code → keep sensitivity at P0/P1 (local_ollama or groq only). Never send private source to gemini_free (P2 only).

This is not implemented yet — it would require a small bridge in Librarian's indexer to call `fw_run` via MCP instead of `OllamaClient`. Worth prototyping as Stage 27 or later.
