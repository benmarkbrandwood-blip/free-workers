**Type: Plan**
**Librarian type:** plan
**Status:** Stages 1–11 complete 2026-12-06. 141/141 tests pass.

---

## Bring-up findings — 2026-12-06 (Stage 11)

**`fw/dashboard.py` — HTML usage dashboard.**
`build_dashboard_data(state_dir)` aggregates all `state/runs/*.json` records into:
- Outcomes breakdown (applied / discarded / pending / failed / refused)
- Runs and tokens by provider
- Daily run timeline (grouped by YYYYMMDD prefix of run_id)
- Top 10 task types (extracted from run_id suffix after timestamp)

`render_html(data)` uses `string.Template` with `$placeholder` syntax to inject a JSON
data blob and stat values into a Chart.js HTML page (dark theme, 4 charts: doughnut,
stacked bar, tokens bar, line timeline). `open_dashboard()` writes to `/tmp/fw_dashboard.html`
and opens it with `webbrowser.open()`.

**New CLI commands:**
- `fw dashboard [--state-dir] [--no-open]` — build and open the dashboard
- `fw install-desktop [--project-dir] [--dest]` — write a `.desktop` launcher entry to
  `~/.local/share/applications/free-workers.desktop` with `Path=<project_dir>` so the
  CWD is set correctly when launched from the app menu

**Provider cleanup (also landed in Stage 10 commit):**
- `sambanova`: disabled — HTTP 402 payment required; no free tier
- `openrouter_free`: disabled — all `:free` models tried return null content (thinking-only)
- `codex_cli`: disabled — requires paid OPENAI_API_KEY
- `nvidia_nim`: dropped entirely — 1000 credits on sign-up only, do not replenish
- `cloudflare`: model updated to `@cf/meta/llama-3.3-70b-instruct-fp8-fast`
- `kiro_cli`: removed `--output-format plain` flag (new version rejects it)
- `allow_scarce` gate removed from router — CLI providers always in candidate list
- `python-dotenv` added; `load_dotenv()` called in `fw/cli.py` and `fw/mcp_server.py`

---

## Bring-up findings — 2026-12-06 (Stage 10)

**`HealthTracker` circuit breaker added (`fw/health.py`).**
Tracks per-provider ban and cooldown state within a process lifetime.
- `AuthError` / `ModelError` → permanent ban for the session (config error, won't self-heal)
- `QuotaError` / `ConnectionError` / `ProviderError` → 60s cooldown (transient, retry later)
- `run_task()` gains `health: HealthTracker | None = None`; skips any provider that is banned or in cooldown before attempting a call.

**MCP server singleton.**
Module-level `_health = HealthTracker()` in `fw/mcp_server.py` persists across `fw_run` calls within the same process, so a provider that returns 401 on call 1 is not retried on call 2.

**`fw_apply` / `fw_discard` timestamp fix (MCP server).**
MCP server `fw_apply` now stamps `applied_at` and `fw_discard` now stamps `discarded_at` on the run JSON instead of deleting the record, consistent with the CLI behaviour from Stage 9.

---

## Bring-up findings — 2026-12-06 (Stage 9)

**`fw report` added.**
`fw/report.py` reads all `state/runs/*.json` files and aggregates by provider:
total runs, ok, failed, applied, discarded, pending, tokens in/out.
`cmd_apply` now writes `applied_at` to the run JSON instead of only applying the
patch; `cmd_discard` now writes `discarded_at` and keeps the run JSON instead of
deleting it. This gives `fw report` a reliable "acceptance rate" signal.
Run records are never deleted — only patch files are removed on discard.

**Acceptance rate definition:**
- `applied`: run_id.json has `applied_at` → patch was explicitly accepted
- `discarded`: run_id.json has `discarded_at` → patch was rejected
- `pending`: ok run, neither outcome recorded yet
- Rate = `applied / ok_total`

---

## Bring-up findings — 2026-12-06 (Stage 8)

**`fw verify` added.**
`fw/verify.py` sends a 10-token probe (`"Reply with the single word OK"`) to
each enabled API provider. Skips disabled providers, those with missing API
keys, and CLI providers (CLI verify not yet supported — deferred). Reports
pass/fail with latency. `fw verify --scarce` flag reserved for future CLI
provider testing. Exit 0 if all results are ok or skipped; exit 1 if any fail.
Does not record against quota (health check, not a production call).

---

## Bring-up findings — 2026-12-06 (Stage 7)

**mcp_server.py uses MCPServer from mcp v2.3.0.**
mcp v2 renamed `FastMCP` to `MCPServer` (import path:
`mcp.server.mcpserver.MCPServer`). The five tools are registered via
`@mcp.tool(description=...)`. The module is runnable as
`python -m fw.mcp_server` (stdio transport). Start with
`python -m fw.mcp_server` and connect from Claude Code's MCP settings.

**Librarian context call deferred.**
The plan calls for an optional `fw/context.py` to call `librarian search`
as a subprocess. Deferred: no task type currently uses it, and the router
doesn't need it. Add when a task type genuinely benefits from context.

---

## Bring-up findings — 2026-12-06 (Stage 6)

**cli_runner.py added.**
`fw/cli_runner.py` holds `CliError`, `messages_to_prompt`, and `run_cli`.
`runner.py` now branches on `cfg.get("kind") == "cli"`: CLI providers get a
single attempt via `run_cli`; API providers keep the existing 2-attempt retry.

**Command construction: subcommand separates before prompt_flag.**
`config/providers.toml` gains `prompt_flag` on `github_copilot_cli`,
`grok_cli`, and `codex_cli`. Grok's `-p` was removed from `subprocess_flags`.
Codex keeps `subcommand = "exec"` and gains `prompt_flag = "-p"`. Construction:
`[command, subcommand?, prompt_flag?, prompt] + subprocess_flags` (or prompt at
end if no prompt_flag).

**Working-directory isolation deferred.**
CLI calls run in the caller's cwd. A per-task git worktree would be safer but
adds complexity; deferred until a provider actually needs it.

**`allow_scarce` gate in router.**
CLI providers are now included by `pick_providers` only when the task has
`allow_scarce: true`. Stage 4 tests continue to pass because none include it.

---

## Bring-up findings — 2026-12-06 (Stage 5)

**runner.py added (not in original architecture).**
The original architecture listed `tasks.py`, `patches.py`, `validate.py`, and
`cli.py` with no orchestration module. In practice, the orchestration logic
(route → call API → retry with feedback → validate → patch) is too large to
live in `cli.py` without making it unreadable. `fw/runner.py` was added to hold
`RunResult`, `run_task()`, and helpers. `cli.py` delegates to it via import.
This is a deviation from the plan's architecture table but not from its intent.

---

## Bring-up findings — 2026-12-05 (supersedes conflicting details below)

Perplexity deep-research run + system check on 2026-12-05. Where these findings
conflict with the original plan sections, the findings below are correct.

**CLI agents: Stage 6 is unblocked.**
The `gh-copilot` extension is dead (archived Oct 2025). The standalone `copilot`
binary is the correct target — and it is already installed at `/usr/bin/copilot`
v1.0.121. No `gh` upgrade is required. The original "Deferred constraint —
Copilot CLI" in §Feasibility is superseded.
Programmatic mode: `-p PROMPT -s --no-ask-user --no-auto-update`. No `--yes`
flag exists; unapproved tool requests are denied by default, so answer-mode
prompts (no shell/write tools) need no approval flags.

**Copilot quota: "50 premium requests/month" is out of date.**
GitHub moved to AI credits billing on 1 June 2026. The Free-tier credit
allowance is not published. Measure it. Conservative cap set to 5 req/day in
`providers.toml` until the credit meter has been observed.

**Codex CLI installed: add as a second CLI agent.**
OpenAI Codex CLI v0.174.0 is at `/home/benbrandwood/.local/bin/codex`. It has
a `codex exec` non-interactive mode. API key requirements and free-tier status
are unverified — run `codex doctor` before enabling. Added to `providers.toml`
as `enabled = false`.

**Cerebras and Mistral: dropped.**
Cerebras no longer has a free tier (requires payment method for $5 trial).
Mistral's Free mode has no API usage (HTTP 402/2314). Both removed from
`providers.toml`. The original providers table below is therefore out of date.

**Groq: verified.** 1,000 req/day, 200K tokens/day, 30 RPM, 8K TPM. No
training (Services Agreement s4.2). The plan's "~1,000 req/day" estimate was
correct. Added to `providers.toml` with verified status.

**OpenRouter: verified.** 50 req/day, 20 RPM. Training status per-provider;
keep the free-model training toggle OFF. Added to `providers.toml`.

**Gemini: unverified.** Free tier exists but daily limits are per-project and
only visible in AI Studio, not published. Training=yes, human review=yes,
Australia not exempt. Added to `providers.toml` as `enabled = false`.

**New provider: Cloudflare Workers AI.** No training (explicit policy), 10K
neurons/day, 300 RPM. Added to `providers.toml` as `enabled = false` pending
card-free signup confirmation.

**Secret scan patterns: ready.**
Patterns sourced from gitleaks and detect-secrets; see
`docs/Pre-send Secret Scan Regex Patterns.md`. Implement in `fw/secrets_scan.py`
during Stage 4.

---

# Plan: Free Workers

> Active plan. When reality contradicts it, add a "Bring-up findings" section at
> the top and leave the original reasoning visible underneath.
> This file lives at the repository root until `docs/` is created; then move it
> to `docs/plan-free-workers.md` and update `docs/_docs_index.md`.

---

## What is being asked

Let Claude hand well-defined, low-risk work to free-tier AI APIs and free CLI
agents, so Claude spends fewer tokens on routine tasks. Claude stays in charge:
it writes the task, checks the result, and decides what is kept.

This project is separate from the Librarian project (the local document index
and context tool at `/home/benbrandwood/Documents/dev/Librarian`). The Librarian
owns docs, summaries, search, and project status. Free Workers only executes
delegated tasks. The two share nothing except an optional read-only call to the
Librarian's search tool to fetch context for a task.

---

## Feasibility constraints

These are the three things that decide whether this is buildable at all. Check
them before writing any code.

**1. The local fallback must be working before anything else.**
Ollama 0.23.0 is running. Available models: `llama3.1:8b` (default for tasks),
`qwen3:4b-instruct` (fast fallback), `nomic-embed-text` (embeddings). The RTX
4060 Laptop has 8 GB VRAM; `llama3.1:8b` fits. This is the only path that is
safe for sensitive content. Stage 2 starts against Ollama only.

**2. Missing tools must be installed before Stage 1 starts.**
`ruff` and `pytest` are not installed; both are required for validation and
tests. `tomli` is not installed; Python 3.10 does not ship `tomllib`. Add all
three to `pyproject.toml` or `requirements-dev.txt` and install into a
dedicated virtualenv (not the ESP-IDF one at
`~/.espressif/python_env/idf6.0_py3.10_env/`) before anything else.
Install command: `python3 -m venv .venv && source .venv/bin/activate &&
pip install tomli httpx ruff pytest`.

**3. The design must never write, commit, or send without review.**
This is the constraint that shapes every other decision. No code path may
apply a patch, commit to git, or call an external provider without an explicit
Claude review step. Stage 5 and all later stages inherit this constraint.
Any path that bypasses it is a defect, not a feature.

**Deferred constraint — Copilot CLI:** `gh` v2.4.0 (installed, 2022) is too old
for the Copilot extension. Stage 6 is blocked until `gh` is upgraded. Do not
attempt Stage 6 until `gh copilot --help` works.

---

## What this project does — and does not do

**Does:** Accept a task request from Claude, pick a free-tier provider, send the
prompt, return a patch and validation result, wait for Claude to review and
decide.

**Does not:**
- Replace Claude's judgement on architecture, security, or multi-file tasks.
- Touch sensitive data (see §Rules in `CLAUDE.md`).
- Run any shell command from model output on its own authority.
- Commit, push, or save over existing files without review.
- Circumvent provider rate limits or terms of service.
- Run without a working local fallback.

---

## Architecture

```
free-workers/
  config/
    providers.toml      # provider table (no secrets — keys live in .env)
    policy.toml         # sensitivity rules, path allow and deny lists
  fw/
    __init__.py
    router.py           # picks a provider for a task
    api_client.py       # OpenAI-compatible HTTP client (uses httpx)
    cli_runner.py       # runs allow-listed CLI agents (e.g. copilot -p)
    quota.py            # tracks usage per provider (SQLite)
    tasks.py            # task definitions and prompt templates
    validate.py         # post-checks (compile, lint, tests, render)
    patches.py          # backup, diff, apply, revert
    cli.py              # `fw run`, `fw status`, `fw providers`
    mcp_server.py       # optional: expose tools to Claude
  state/
    usage.db            # quota counters (gitignored)
    runs/               # one JSON file per run (gitignored)
    patches/            # diffs awaiting review (gitignored)
  tests/
  docs/
  .venv/                # gitignored
  .env                  # gitignored — API keys only
  .gitignore
  CLAUDE.md
  pyproject.toml
  README.md
```

### Task request format
```json
{
  "task": "docstrings",
  "files": ["src/plot.py"],
  "line_range": [10, 60],
  "instructions": "Add Google-style docstrings. Do not change code.",
  "sensitivity": "normal",
  "validate": ["python -m py_compile src/plot.py"],
  "prefer": ["groq", "cerebras"],
  "max_tokens": 1500
}
```

### Result format
```json
{
  "run_id": "2026-12-05T16-55-02_docstrings",
  "provider": "groq",
  "status": "ok",
  "patch": "state/patches/2026-12-05T16-55-02_docstrings.diff",
  "validation": {"passed": true, "output": ""},
  "tokens_in": 900,
  "tokens_out": 420,
  "notes": "One function skipped: ambiguous behaviour."
}
```

---

## Rules

The seven operational rules (what may be sent where, how secrets are handled,
what workers may never do) belong in `CLAUDE.md` §Working conventions — not
here. Stage 1 creates `CLAUDE.md` and that is where they are written.

For now, the rules from the original design are:
1. Claude reviews all worker output before anything is committed, saved, or sent.
2. Never send sensitive content to a free provider. Free tiers often permit
   training on submitted data. Sensitive = research data, participant/student
   data, credentials, keys, unpublished manuscripts, anything marked
   confidential, anything from the user's employer unless explicitly allowed.
   When unsure, use the local model or do the task directly.
3. Never put secrets in prompts, logs, or the repository. Keys in `.env` only.
4. Workers never run shell commands from model output on their own. Only Claude,
   or an allow-listed validation command, runs anything.
5. Respect each provider's terms and rate limits. No multiple accounts, no
   disguised automation, no bypassing approval prompts.
6. Provider details live in config, not code. Every provider is unreliable and
   replaceable.
7. Work covered by an employer or university policy follows that policy. If the
   user's organisation restricts AI tool use, stop and ask.

Move these to `CLAUDE.md` in Stage 1.

---

## What to delegate and what not to

### Good tasks
- Boilerplate: docstrings, type hints, comments, README sections, config files.
- Mechanical edits: renames, formatting, colour or label changes, simple chart
  styling.
- Summaries and first-pass reviews of non-sensitive text or code.
- Generating test cases or sample data from a clear specification.
- Translating small snippets between languages when the behaviour is simple.
- Drafting alternatives (e.g. three function-name options) for Claude to pick
  from.

### Bad tasks
- Anything needing judgement across many files, architecture decisions,
  security-sensitive code.
- Anything with sensitive data (see §Rules).
- Tasks that cannot be validated cheaply.
- Open-ended work with no clear acceptance check.

Rule of thumb: delegate if the task fits in one prompt of about 2,000 tokens,
touches one file, and can be checked by a command or a quick diff read.

---

## Providers

Maintained in `config/providers.toml`. Values below are starting points as of
December 2026. **Verify before use; free tiers change without notice.**

Each entry in config records: `name`, `kind` (api or cli), `base_url` or
`command`, `model`, `api_key_env`, `requests_per_minute`, `requests_per_day`,
`allows_training` (true, false or unknown), `sensitive_ok` (true only for
local), and `notes`.

| Name | Type | Free allowance (verify) | Good for |
|---|---|---|---|
| local_ollama | OpenAI-compatible, localhost | Unlimited, limited by GPU | Sensitive/private tasks, offline fallback, all Stages 1–2 work |
| groq | OpenAI-compatible API | ~1,000 req/day (verify) | Fast bulk summaries and drafts |
| cerebras | OpenAI-compatible API | ~1M tokens/day (verify) | Bulk text work |
| openrouter | OpenAI-compatible API | Models ending `:free`, ~50 req/day without credit | Backup and model variety |
| mistral | OpenAI-compatible API | Large monthly token allowance, may allow training | Non-sensitive bulk work only |
| google_ai_studio | Gemini API | Small daily limits, may allow training outside some regions | Backup, long documents (non-sensitive) |
| github_copilot_cli | CLI (`copilot -p "..."`) | ~50 premium req/month (Copilot Free) | Occasional tasks needing repo-aware edits — Stage 6 only |
| perplexity | OpenAI-compatible API (api.perplexity.ai) | Paid; `sonar` (search) and `sonar-deep-research` (multi-step loop) | Internet fact-checking, up-to-date info lookups, deep research drafts — non-sensitive only |

**Provider notes:**
- Gemini CLI's free personal-account sign-in stopped 18 June 2026. Do not use it.
- Copilot Free is for accounts without an organisational Copilot licence. Ask
  the user which applies before Stage 6. `gh` must be upgraded first.
- Perplexity `sonar-deep-research` runs a multi-step autonomous research loop
  (minutes, not seconds) and returns a cited markdown report. Set `max_tokens`
  high and expect latency. `allows_training = false`, `sensitive_ok = false`.
  Add a task type `research_draft` that calls this model and stores the response
  as a markdown file for Claude to review. Verify model names before use — they
  change frequently.
- Ollama models on this machine: `llama3.1:8b` (default), `qwen3:4b-instruct`
  (fast), `nomic-embed-text` (embeddings), `gemma:2b`, `gemma3:1b`.

---

## Task templates

Temperature 0.1–0.2. Output as a unified diff or a single fenced code block,
nothing else. All templates include: "Change only what is asked; if unsure, say
UNCLEAR and stop." Input is limited to the requested file or line range.

| Task | Prompt gist | Validation |
|---|---|---|
| docstrings | Add docstrings and type hints; do not change logic | compile, lint |
| rename | Rename symbol X to Y in this file | compile, tests |
| ui_style | Change the stated colour, font, label or padding in this GUI code | compile, optional headless import |
| chart_style | Change titles, labels, colours, legend or axis settings | run script with non-interactive backend, save figure |
| summarise | Summarise this non-sensitive text in under N words | length check |
| tests_draft | Draft unit tests for this function from the stated behaviour | run the tests; Claude reviews meaning |
| alternatives | Give three options for the stated problem | none; Claude chooses |
| research_draft | Deep-research question via Perplexity `sonar-deep-research` | length and citation check; Claude reviews content |

---

## Research queries for Perplexity (deep research mode)

Run these before Stage 1. The results go into `docs/research/` and anything
that changes a decision in this plan is recorded here with the date.

Per guide §7, each query is structured: (1) form instructions, (2) permission
to disagree and find nothing, (3) specific setup, (4) the question, (5) what
is already established, (6) what a useful answer would change.

---

### Query 1 — Free-tier provider state, December 2026

```
Format: Markdown. Inline citations (source name, URL, date accessed).
Prefer official documentation and ToS pages over third-party summaries.
Where the documentation is ambiguous or the tier has changed recently, say so.
If you find nothing current, say that explicitly.

Setup: I am building a Python tool that sends prompts to free-tier AI APIs on
behalf of a local agent. Each provider must have an OpenAI-compatible endpoint
or a documented CLI interface. I am on Linux. I will not create multiple
accounts and I will not disguise the automation.

Question: For each of the following providers, what is the current free-tier
allowance (requests per day or tokens per day), does the free tier permit the
provider to use submitted data for model training (yes / no / unclear), and is
programmatic/API automation explicitly permitted in the terms of service?
Providers: Groq, Cerebras, OpenRouter (free-tier models), Mistral (free tier),
Google AI Studio (Gemini API).

Established: As of the last check (late 2026), Groq offered ~1,000 req/day,
Cerebras ~1M tokens/day, OpenRouter ~50 req/day on :free models, Mistral had a
large monthly allowance. All allowances should be treated as unverified.

What a useful answer changes: which providers go into config/providers.toml as
verified, which get a note saying "unverified — check before use", and which
should be dropped entirely because their terms prohibit automation.
```

---

### Query 2 — GitHub Copilot CLI programmatic interface, December 2026

```
Format: Markdown. Inline citations with URLs and dates. If the documented
interface changed after June 2026, note the change and the date.
If you find conflicting information, show both and say which is more recent.

Setup: I have gh v2.4.0 installed (from Ubuntu 22.04 packages, 2022). I need
to upgrade gh and then use the Copilot CLI extension programmatically — that is,
invoke it from a Python subprocess, capture its output as text, and not interact
with it via a terminal. I am on Ubuntu Linux.

Question: (a) What is the minimum gh version required for the gh-copilot
extension as of December 2026, and what is the recommended upgrade path on
Ubuntu? (b) What is the documented programmatic (non-interactive) interface for
gh copilot — specifically, is there a flag or mode that returns plain text
output without prompting, and does it support a --yes or similar flag that
avoids interactive confirmation? (c) Does Copilot Free (personal account, no
organisational licence) allow programmatic use, and what is the current
premium-request quota per month?

Established: The plan assumes ~50 premium requests per month. The 2024-era
interface used `gh copilot suggest` and `gh copilot explain`. Interactive
approval prompts were a known friction point.

What a useful answer changes: whether Stage 6 (Copilot CLI integration) is
worth attempting at all given current interface limitations, and what the exact
subprocess command looks like.
```

---

### Query 3 — New free-tier providers worth adding, December 2026

```
Format: Markdown. One paragraph per provider, with an inline citation (URL,
date). Prioritise providers that have existed for at least six months and have
a stable documented API. Flag anything that launched after October 2026 as
"new, verify stability".

Setup: I already have Groq, Cerebras, OpenRouter, Mistral, Google AI Studio,
and Perplexity in my provider list. I am looking for providers I may have
missed — specifically ones with an OpenAI-compatible chat-completion endpoint,
a genuine free tier (not just a trial), and terms that permit automation.

Question: Are there any AI inference providers with a free tier and an
OpenAI-compatible API that became notable between January 2026 and December 2026
and that are not in the list above? For each, give: the name, the base URL, the
free-tier limit, whether the terms permit training on submitted data, and whether
automation/API use is explicitly allowed.

Established: The main free-tier providers as of mid-2026 were the ones listed.
Gemini CLI's free personal-account sign-in stopped 18 June 2026.

What a useful answer changes: which new rows get added to config/providers.toml.
```

---

### Query 4 — Regex patterns for pre-send secret scanning

```
Format: Markdown code blocks (Python regex strings). One block per secret type.
Cite the source for each pattern (CVE, documentation, prior art). If a pattern
has known false-positive problems, say so. Where you find nothing authoritative,
say that explicitly.

Setup: I am writing a Python function that scans a prompt string before sending
it to an external AI provider. The goal is to catch the most common accidentally
included secrets — not to be an exhaustive security scanner — and refuse to send
if any match. The function should be fast (no external calls, pure regex) and
err on the side of false positives for high-confidence patterns.

Question: What are the current recommended Python regex patterns for detecting
the following secret types in a free-form text string: (1) generic API keys
(long alphanumeric strings with common prefixes like sk-, ak-, etc.), (2) AWS
access key IDs, (3) PEM private key headers, (4) GitHub personal access tokens
(classic and fine-grained), (5) generic bearer tokens in HTTP header format?

Established: The plan calls for a pre-send secret scan in Stage 4. The
implementation is a simple `re.search` over the full prompt text before the
HTTP call.

What a useful answer changes: the exact regex set in validate.py's secret
scanner, and whether to use an existing library (like detect-secrets) instead
of hand-rolled patterns.
```

---

## Stages

Each stage ends with something observable. Do not begin the next stage until
you have observed it. Per guide §3: "It builds is not observation."
Per guide §5: dry-run before the first write. Commit before moving to the
next stage.

For the full staged-implementation safety protocol, see
`docs/staged_implementation.md` (create this in Stage 1 from the Librarian
template).

---

### Stage 1 — Scaffolding, CLAUDE.md, and config

**What this stage does:**
- Create the directory layout from §Architecture.
- Create `CLAUDE.md` with all eight required sections from guide §2. Copy the
  seven rules from §Rules of this plan into `CLAUDE.md` §Working conventions
  and remove them from this plan body.
- Write `.gitignore` before the first commit. Must include: `state/`, `.env`,
  `.venv/`, `__pycache__/`, `*.pyc`, `*.egg-info/`.
- Create `config/providers.toml` with `local_ollama` and one placeholder free
  API entry. No secrets in this file.
- Create `config/policy.toml` with an empty allow-list and a sensitivity
  default of `normal`.
- Implement `fw providers`: prints each provider name, whether its key env var
  is set (yes/no — never the key value), and its daily limit from config.
- Create `docs/` with `_docs_index.md`, `staged_implementation.md` (from
  Librarian template), and move this plan to `docs/plan-free-workers.md`.
- Write the CLAUDE.md memory file and add the pointer to `MEMORY.md`.

**Acceptance test (observable):**
Run `fw providers`. Output shows `local_ollama` as configured, one placeholder
provider with key `NOT SET`. A missing config file produces a named error, not
a traceback. `git status` shows only intentional files staged; `state/` and
`.env` are absent from the tracked list.

---

### Stage 2 — API client

**What this stage does:**
- Implement `fw/api_client.py`: OpenAI-compatible chat completion, timeout,
  retry with backoff on 429 and 5xx, clear error on auth failure.
- Uses `httpx` (already installed).
- Read base URL, model, and context limit from config.

**Acceptance test (observable):**
Against `local_ollama`: send prompt `{"messages": [{"role": "user", "content":
"Reply with the single word: OK"}]}` to `llama3.1:8b`. Response contains "OK".
Time the call; it completes under 30 s. Set `OLLAMA_BASE_URL` to a bad port;
error message names the URL and says "connection refused", not a Python
traceback. Set a correct URL but wrong model name; error message names the model.

---

### Stage 3 — Quota tracking

**What this stage does:**
- `fw/quota.py` records each request (provider, time, tokens in, tokens out)
  in `state/usage.db` (SQLite).
- Exposes `remaining(provider)` → (requests today, requests today limit).
- Enforces requests-per-minute and requests-per-day from config with a 10 %
  safety margin. Stops before hitting limits; does not rely on API errors.

**Acceptance test (observable):**
In a test config, set `local_ollama` daily limit to 3. Make 3 requests via
`api_client.py`. Attempt a 4th; `remaining()` returns 0 and `router.py` logs
"local_ollama: quota exhausted, skipping". `fw status` shows the counter. Delete
`usage.db`; counter resets to 0.

---

### Stage 4 — Router and policy

**What this stage does:**
- `fw/router.py` input: task request. Output: ordered list of providers.
- Rules: sensitive tasks (`sensitivity != "normal"`) go to `local_ollama` only.
  Providers with `allows_training = true` or `unknown` are used only for
  `normal` tasks on files matching the allow-list in `policy.toml`. Skip
  providers over quota. Respect `prefer` list from the task request.
- Pre-send secret scan: refuse any prompt matching the patterns from §Research
  Query 4 (populate after Perplexity answer). Log the match type, not the
  matched string.

**Acceptance test (observable):**
(a) Task with `sensitivity: "private"` → router log shows only `local_ollama`
considered. (b) Task with `sensitivity: "normal"`, `allows_training: unknown`
provider → router log shows provider included. (c) Insert a string matching
`sk-[A-Za-z0-9]{48}` into the instructions field → router refuses with "secret
pattern detected" before making any network call. (d) Set all providers over
quota except `local_ollama` → task routes to `local_ollama`.

---

### Stage 5 — Tasks, validation, and patches

**What this stage does:**
- Implement task templates from §Task templates in `fw/tasks.py`.
- `fw/patches.py`: copy original to a timestamped backup in `state/patches/`,
  produce a unified diff, store it. Never edit files directly.
- `fw/validate.py`: run only commands from the request's `validate` list that
  match the allow-list in `policy.toml` (e.g. `python -m py_compile`, `ruff
  check`, `pytest -q <path>`). Refuse anything else.
- On validation failure: retry once, passing the error back. If it still fails,
  mark the run `failed`, discard the patch, and return a message telling Claude
  to do the task itself.

**Acceptance test (observable):**
Run `fw run` with a `docstrings` task on a one-function test file. A `.diff`
file appears in `state/patches/`. Run `python -m py_compile` on the patched
content; it exits 0. `fw review <run_id>` prints the diff. Now corrupt the
model output deliberately (remove a closing bracket); rerun; run exits with
status `failed` and the diff file is absent. No file on disk was modified at
any point.

---

### Stage 6 — CLI agents (Copilot)

**Prerequisite:** `gh copilot --help` works (gh upgraded, extension installed).
Do not begin this stage until that command succeeds. See §Feasibility.

**What this stage does:**
- `fw/cli_runner.py` runs `copilot -p "<prompt>"` with a timeout, working
  directory limited to a copy or git branch, and a narrow tool allow-list.
- Require `allow_scarce: true` in the task request. Show remaining premium
  quota before every call.
- Capture the resulting git diff as the patch and pass it through the review
  flow as usual.

**Acceptance test (observable):**
In a scratch git repository, run `fw run` with `task: "docstrings"`,
`allow_scarce: true`. `gh copilot` runs (visible in the log), a diff appears
in `state/patches/`, and `fw status` shows the Copilot quota counter decremented
by 1. Without `allow_scarce: true`, the request is refused before any network
call with a message stating the quota cost.

---

### Stage 7 — Claude integration via CLI and MCP

**What this stage does:**
- Expose via CLI and optionally MCP: `fw_run(task_request)`, `fw_status()`,
  `fw_review(run_id)`, `fw_apply(run_id)`, `fw_discard(run_id)`.
- Add a `CLAUDE.md` section (§Using Free Workers) with the working rules from
  §Working rules below.
- Wire up the optional Librarian read-only context call: when the router needs
  context, it may call `librarian search <query>` as a subprocess. Keep this
  optional; it must not block task execution if Librarian is not running.

**Acceptance test (observable):**
Call `fw_run` with a docstrings task. Call `fw_status` and confirm the quota
counter matches. Call `fw_review` and confirm the diff is returned. Call
`fw_discard` and confirm the diff file is gone and the run is marked discarded.
MCP server starts with `python -m fw.mcp_server` without error and lists the
five tools.

---

## Working rules (add to CLAUDE.md §Using Free Workers in Stage 7)

1. Use `fw_run` for small, clear, low-risk, single-file tasks from §What to
   delegate. Do not use it for sensitive material or tasks needing judgement.
2. Call `fw_status` first. If quotas are low, do the task directly or wait.
3. Always read the diff from `fw_review` before `fw_apply`. Run the project's
   tests after applying.
4. If a worker fails twice, do the task yourself. Do not keep retrying.
5. Never use more than one scarce provider call (Copilot CLI) per session
   unless the user says otherwise.
6. Keep a one-line note per delegated run in the session notes: task, provider,
   accepted or discarded.

---

## What cannot be built yet

- **Copilot CLI integration (Stage 6):** blocked on `gh` upgrade. Deferred.
- **Perplexity `research_draft` task:** not a free tier; requires a paid API
  key. Treat as an optional add-on, not core.
- **Any provider with unverified terms:** Groq, Cerebras, OpenRouter, Mistral,
  and Google AI Studio allowances are listed as starting points only. Do not
  add them to `providers.toml` as `verified` until §Research Query 1 has been
  run and its findings recorded here.

---

## Order of work

1. Run the four Perplexity research queries from §Research queries. Record any
   decision changes in this document with the date.
2. Install missing dependencies (§Feasibility constraint 2).
3. Stage 1 (scaffolding and CLAUDE.md) — commit before Stage 2.
4. Stage 2 (API client against Ollama) — commit before Stage 3.
5. Stages 3–5 (quota, router, tasks) with Ollama and one verified free API.
6. Use it for a week on trivial tasks; run `fw report`; check acceptance rate.
7. Add Stages 6–7 only if acceptance rate is above 60 % and tokens are being
   saved.

---

## Measuring whether this helps

Log for each run: provider, tokens in, tokens out, time taken, whether the
patch was accepted unchanged, edited, or discarded.

`fw report` (weekly): requests by provider, acceptance rate, estimated Claude
tokens saved. If acceptance rate falls below ~60 % for a task type, stop
delegating that type.

---

## Results

*(Appended as stages complete, with dates. A stage that failed stays in this
section. Do not rewrite — supersede.)*

| Date | Stage | Outcome | Notes |
|---|---|---|---|
| 2026-12-05 | 1 — Scaffolding and config | **Passed** | `fw providers` lists all 10 providers; key env vars detected correctly when .env is sourced; missing config gives named error (not traceback). 3/3 tests pass. |
| 2026-12-05 | 2 — API client | **Passed** | Ollama replied "OK" in 11.5 s (under 30 s limit); bad port gives named connection error; bad model name gives ModelError naming the model. 10/10 tests pass (7 unit, 3 integration). |
| 2026-12-05 | 3 — Quota tracking | **Passed** | SQLite usage.db records per-provider requests; 90% safety margin enforced for RPD and RPM; can_proceed() returns "quota exhausted, skipping" with provider name; fw status shows live counts; delete DB resets counter. 11/11 tests pass. |
| 2026-12-06 | 4 — Router and secret scan | **Passed** | 23/23 tests pass. |
| 2026-12-06 | 5 — Tasks, validation, patches, fw run/review/apply/discard | **Passed** | 51/51 tests pass. |
| 2026-12-06 | 6 — CLI agent routing | **Passed** | cli_runner.py added; allow_scarce gate; 14 new tests. 65/65 tests pass. |
| 2026-12-06 | 7 — MCP server | **Passed** | 5 tools registered; registered in ~/.claude.json; 9 new tests. 88/88 tests pass. |
| 2026-12-06 | 8 — fw verify | **Passed** | 10-token probe per enabled API provider; skip disabled/missing-key/CLI; exit 0 if no failures; does not count against quota. 11 new tests. 99/99 tests pass. |
| 2026-12-06 | 9 — fw report | **Passed** | Aggregates state/runs/*.json by provider. apply stamps applied_at; discard stamps discarded_at (no longer deletes run JSON). 11 new tests. 110/110 tests pass. |
