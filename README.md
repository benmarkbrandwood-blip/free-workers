# free-workers

[![PyPI](https://img.shields.io/pypi/v/free-workers)](https://pypi.org/project/free-workers/)

Lets Claude delegate small, single-file tasks to free-tier AI APIs and free CLI
agents, so Claude spends fewer tokens on routine work. Claude writes the task,
checks the result, and decides what is kept.

**Hard constraint: this project must never cost money.** Only providers with
`billing = "none"` are used. No payment method is ever attached to any account.
When quota is exhausted, the tool stops and reports — it never falls back to a
paid model.

---

## Status

Stages 0–8 + Stages 22–26 complete. 453 tests passing.

Working commands: `fw run`, `fw review`, `fw apply`, `fw accept`, `fw discard`,
`fw status`, `fw verify`, `fw report`, `fw prompts`, `fw bench`, `fw dashboard`,
`fw install-mcp`, `fw install-desktop`, `fw providers`. MCP server with 6 tools.

---

## Install

Available on PyPI: https://pypi.org/project/free-workers/

```bash
pip install "free-workers[mcp]"
fw init        # writes ~/.free-workers/.env and editable config
```

Add your API keys to `~/.free-workers/.env`, then register the MCP server with
Claude Code:

```bash
claude mcp add --scope user free-workers -- "$(which fw-mcp)"
```

Config, keys and run state live in `~/.free-workers` (set `FW_HOME` to move
them). The CLI agents start turned off, because they can train on your data until
you opt out. After opting out, set `enabled = true` for that agent in
`~/.free-workers/config/providers.toml`.

If you ran `fw init` with 0.1.14, it turned the CLI agents on: set
`enabled = false` for any you have not opted out of.

Or to develop from source (Python 3.10+ required):

```bash
python3.10 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

From a source checkout, use `pip install -e ".[dev,mcp]"`, copy `.env.example`
to `.env`, and register `.venv/bin/fw-mcp` the same way.

Check everything is working:

```bash
fw status
fw verify    # sends a 10-token probe to each enabled provider
```

---

## Quick usage

**CLI shorthand** — no JSON file needed:

```bash
fw run docstrings fw/quota.py
fw run summarise fw/report.py
fw run web_search --allow-scarce --instructions "What is the latest Python release?"
fw run type_hints fw/config.py --only gemini_free
```

Or write a task JSON for more control (required for `max_tokens`, `prefer`, etc.):

```json
{
  "task": "docstrings",
  "files": ["fw/runner.py"],
  "sensitivity": "P2",
  "only": "gemini_free",
  "max_tokens": 8000
}
```

**Workflow for code tasks** (docstrings, rename, type_hints, tests_draft):

```bash
fw run <task_type> <file>  # delegates to best available provider
fw review <run_id>         # read the diff — always do this
fw apply <run_id>          # apply if correct; run tests after
fw discard <run_id>        # discard if wrong
```

**Workflow for text/JSON tasks** (summarise, web_search, audit_checklist, extract_facts):

```bash
fw run <task_type> <file>  # or --instructions "..."
fw review <run_id>         # read the output
fw accept <run_id>         # mark as accepted (resolves pending state)
fw discard <run_id>        # discard if wrong
```

**MCP tools** (available in Claude Code after registering the server):

```python
fw_status()
fw_run({"task": "docstrings", "files": ["fw/quota.py"], "sensitivity": "P2"})
fw_review(run_id)
fw_apply(run_id)           # code tasks
fw_accept(run_id)          # text/JSON tasks
fw_discard(run_id, discard_reason="truncated — file too long")
```

---

## Task types

| Task type        | What it does                                           |
|------------------|--------------------------------------------------------|
| `docstrings`     | Add docstrings to public functions                     |
| `rename`         | Rename symbols for clarity                             |
| `type_hints`     | Add type annotations                                   |
| `tests_draft`    | Draft unit tests for a module                          |
| `review`         | Code review — returns findings as JSON                 |
| `audit_checklist`| Security/quality checklist against a file              |
| `extract_facts`  | Extract structured facts from a file                   |
| `log_summarise`  | Summarise log output                                   |
| `triage`         | Triage a list of issues or findings                    |
| `summarise`      | Summarise a file or document                           |
| `alternatives`   | Generate alternative implementations                   |
| `fix_defect`     | Fix a described defect (CLI agents only, scarce quota) |
| `web_search`     | Search the web and return current information (kiro_cli only, scarce quota) |

**File size:** The bottleneck is `max_tokens`, not the context window. Gemini
handles 500–1000+ line files cleanly with `"max_tokens": 8000–16000`. Groq
truncates at ~80 lines regardless. Always check that `fw review` does not show
large deletions — truncation looks like a deletion, not an error.

---

## Providers

| Provider             | Kind | Privacy | Notes                                       |
|----------------------|------|---------|---------------------------------------------|
| `local_ollama`       | API  | P0      | llama3.1:8b; no quota limit; needs GPU lock |
| `groq`               | API  | P1      | 1000 req/day; does not train on data        |
| `gemini_free`        | API  | P2      | trains on data; public content only         |
| `cloudflare`         | API  | P1      | 10000 neurons/day; does not train on data   |
| `github_copilot_cli` | CLI  | P1      | AI credits; opt out of training first       |
| `kiro_cli`           | CLI  | P1      | 50 credits/month; opt out of training first |
| `grok_cli`           | CLI  | P2      | Cursor quota (~3–4 calls/session); scarce   |

Providers are configured in `config/providers.toml`. Keys go in `.env` only.

### Privacy levels

- **P0** — sensitive content; local model only.
- **P1** — private/hobby content; local + providers that do not train on data.
- **P2** — public content only; any enabled provider.

Default for unlabelled tasks: P0 (most restrictive). Most free API providers
require P2.

---

## Routing

The router picks the provider automatically based on task type, quota headroom,
and latency. The order is derived from bench results and stored in
`config/providers.toml` under `[task_routes]`.

Default order per task type (from bench results, 2026-12-08):

| Task type        | First choice    | Fallbacks                    |
|------------------|-----------------|------------------------------|
| `docstrings`     | gemini_free     | cloudflare, groq             |
| `rename`         | groq            | cloudflare, gemini_free      |
| `type_hints`     | gemini_free     | cloudflare, groq             |
| `tests_draft`    | gemini_free     | groq, cloudflare             |
| `review`         | gemini_free     | cloudflare                   |
| `audit_checklist`| groq            | cloudflare, gemini_free      |
| `extract_facts`  | gemini_free     | cloudflare                   |
| `log_summarise`  | groq            | cloudflare, gemini_free      |
| `triage`         | cloudflare      | gemini_free, groq            |
| `summarise`      | gemini_free     | groq, cloudflare             |
| `alternatives`   | groq            | gemini_free, cloudflare      |
| `fix_defect`     | kiro_cli        | github_copilot_cli           |
| `web_search`     | kiro_cli        | —                            |

To pin a specific provider, add `"only": "groq"` to the task JSON. To set a
preference order, add `"prefer": ["cloudflare", "groq"]`.

For `fix_defect` and `web_search`, add `"allow_scarce": true` (or `--allow-scarce`
on the CLI) — these providers have limited quota.

---

## Bench harness

The bench harness runs named test cases against one or more providers and
records latency, token counts, validation pass/fail, precision, and recall.
Results are saved to `bench/results/`.

```bash
fw bench s1_docstrings --providers groq,gemini_free
fw bench --stage s3 --providers groq,gemini_free,cloudflare
fw bench --all --providers gemini_free
```

Cases are stored in `bench/cases/<case_id>/case.json` with an optional
`ground_truth.json`. Bench runs use `bench/state/` so they don't appear in
`fw dashboard` or `fw report`, but quota is counted against the production
database — real limits apply.

---

## Librarian context injection

For `review` and `extract_facts` tasks, the router optionally injects docstring
summaries from the Librarian index to give the worker more context without
sending the full codebase. This requires the Librarian MCP server to be running
and the project to be indexed (`librarian index free-workers`).

---

## Architecture

```
free-workers/
  config/
    providers.toml       # provider table (no secrets — keys in .env)
    policy.toml          # privacy defaults by path, validation allow-list
  fw/
    api_client.py        # OpenAI-compatible HTTP client (httpx, retry/backoff)
    cli_runner.py        # CLI agents in an isolated temp dir
    router.py            # picks provider by privacy, quota, health, latency
    health.py            # circuit breaker; ban on auth errors, cooldown on 429
    quota.py             # SQLite usage counters; stops at 90% of each limit
    secrets_scan.py      # blocks any prompt containing key patterns
    context.py           # optional Librarian lookups for context injection
    tasks.py             # task schema and templates
    validate.py          # allow-listed validation commands (py_compile, etc.)
    patches.py           # git worktrees, diffs, apply, revert
    verify.py            # fw verify — 10-token health check per provider
    report.py            # fw report — acceptance rate, tokens, task type stats
    dashboard.py         # fw dashboard — HTML dashboard (Chart.js)
    bench.py             # bench harness: run_case, run_stage, score_findings
    mcp_server.py        # MCP server — 6 tools: fw_run, fw_status, fw_review,
                         #   fw_apply, fw_accept, fw_discard
    cli.py               # entry point for all fw subcommands
  bench/
    cases/               # case.json + ground_truth.json per case
    results/             # saved BenchResult records
  state/                 # gitignored — usage.db, patches, outputs, verify cache
  tests/
```

**Key safety properties:**

- Secret scanner runs on every outgoing prompt, before any provider call.
- CLI agents run in a throwaway temp dir with no access to the repo or `.env`.
- Workers never execute shell commands from model output.
- The router refuses any provider with `billing != "none"`.
- Claude always reviews output before it is applied.

---

## Development

```bash
pytest                        # 453 tests
ruff check fw/ tests/         # lint

fw report                     # acceptance rate, tokens delegated, per-task breakdown
fw prompts                    # group discard reasons by task type
fw dashboard                  # open HTML dashboard in browser
```

Full design notes and provider research are in `docs/free-workers-plan.md`.
