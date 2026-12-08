# Free Worker Functionality

**Last verified:** 2026-12-08 · Stages 1–13 + 22–26 complete · 453/453 tests pass

---

## Overview

Free Workers routes small, single-file tasks to free-tier AI providers so Claude can delegate routine work without spending paid tokens. Claude stays in control: it writes the task, reviews the diff, and decides whether to apply or discard.

**Two interfaces** expose the same five operations:
- **MCP tools** — available to Claude in any session once `free-workers` is registered in `~/.claude.json`
- **CLI** (`fw` command) — shell commands, entry point `fw/cli.py`

**Hard constraints (never broken):**
- Only providers with `billing = "none"` in config. The router refuses all others.
- Patches are **never applied automatically**. `fw_apply`/`fw apply` require an explicit call after `fw_review`.
- The secret scanner blocks any outgoing prompt containing credentials or keys.
- When all quota is exhausted the system stops and reports — no paid fallback.

---

## MCP Tools

Registered in `~/.claude.json` → `mcpServers.free-workers`. Server started via:

```
/home/benbrandwood/Documents/dev/free-workers/.venv/bin/python -m fw.mcp_server
```

Entry point: `fw/mcp_server.py` — `MCPServer` from `mcp v2.3.0` (stdio transport).

### `fw_run(task_json: str) → str`

Runs a task on a free-tier provider. `task_json` is a JSON object string.

**Task fields:**

| Field | Type | Required | Description |
|---|---|---|---|
| `task` | str | yes | Template name: `docstrings`, `rename`, `summarise`, `tests_draft`, `alternatives`, `review`, `audit_checklist`, `extract_facts`, `log_summarise`, `triage`, `type_hints`, `fix_defect`, `web_search` |
| `files` | list[str] | no | Absolute paths to source files |
| `sensitivity` | str | no | `"normal"` (P2), `"P1"`, `"P0"` / `"sensitive"`. Default: `"normal"` |
| `validate` | list[str] | no | Allow-listed commands to run against the patched output |
| `instructions` | str | no | Extra instructions appended to the prompt |
| `only` | str | no | Pin exactly one provider — no fallback. Overrides `prefer` and `task_routes`. |
| `prefer` | list[str] | no | Provider names to try first (falls back to `task_routes` defaults if omitted) |
| `allow_scarce` | bool | no | Set `true` to include CLI providers (Copilot, Kiro) |
| `max_tokens` | int | no | Max tokens for the response (default: 2000) |
| `chunk_lines` | int | no | Split the first file into chunks of this many lines and merge JSON outputs (for long `extract_facts` files) |

**Returns:** `"ok  run_id=<id>  provider=<name>\npatch: <path>"` on success, or `"refused: …"` / `"failed [<status>]: …"`.

**Always call `fw_review` before `fw_apply`.**

---

### `fw_status() → str`

Shows quota usage for all configured providers.

**Returns:** Formatted table of `PROVIDER / USED TODAY / DAILY CAP / USED/MIN / MIN CAP`.

**Live output (2026-12-06):**
```
PROVIDER                 USED TODAY   DAILY CAP    USED/MIN   MIN CAP
----------------------------------------------------------------------------
local_ollama             0            unlimited    0          --
groq                     0            900          0          27
openrouter_free          0            45           0          18
cloudflare               0            unlimited    0          270
github_copilot_cli       0            4            0          --
kiro_cli                 0            45           0          --
```

Caps are 90% of configured limits (safety margin in `QuotaTracker`).

---

### `fw_review(run_id: str) → str`

Returns the unified diff for a completed run.

**Returns:** Unified diff text (`--- a/file`, `+++ b/file`, `@@` hunks), or `"error: no patch found for run '<id>'"`.

**Always read this before calling `fw_apply`.**

---

### `fw_apply(run_id: str) → str`

Applies a reviewed patch to its source file by writing the stored patched content.

**Returns:** `"applied <run_id> → <file_path>"`, or an error string if the run record is missing or status is not `"ok"`.

---

### `fw_discard(run_id: str) → str`

Deletes the diff files for a run and stamps `discarded_at` on the run record (run JSON is kept for `fw report`).

**Returns:** `"discarded <run_id>"`.

---

## CLI Commands

Entry point: `fw/cli.py` → `main()` → argparse subparsers.

| Command | Function | Description |
|---|---|---|
| `fw run <task.json>` | `cmd_run()` | Run a task from a JSON file |
| `fw status` | `cmd_status()` | Show quota usage |
| `fw review <run_id>` | `cmd_review()` | Print the diff |
| `fw apply <run_id>` | `cmd_apply()` | Apply patch; stamps `applied_at` on run record |
| `fw discard <run_id>` | `cmd_discard()` | Delete patch files; stamps `discarded_at` on run record |
| `fw providers` | `cmd_providers()` | List providers with key status |
| `fw verify [--scarce]` | `cmd_verify()` | Send a 10-token probe to each enabled API provider |
| `fw report [--state-dir]` | `cmd_report()` | Aggregate run records: acceptance rate, tokens delegated |

All commands accept `--state-dir <path>` to override the default `./state/` directory.

Exit codes: `0` = ok, `1` = failed, `2` = refused (secret detected or policy violation).

---

## Code Touch Points

### `fw_run` / `fw run` call graph

```
fw_run(task_json)                    fw/mcp_server.py:fw_run
  json.loads(task_json)
  config.load_providers()            fw/config.py         ← reads config/providers.toml
  QuotaTracker()                     fw/quota.py          ← opens state/usage.db
  runner.run_task(task, providers,
                  tracker, state_dir)

    runner.run_task()                fw/runner.py:run_task
      router.pick_providers()        fw/router.py
        secrets_scan.find_secrets()  fw/secrets_scan.py   ← 9 compiled regex patterns
        tracker.can_proceed()        fw/quota.py          ← 90% limit check
      
      ┌── API provider path ──────────────────────────────────────────────────
      │   health.is_available()      fw/health.py         ← skip if banned/cooling
      │   ApiClient(cfg)             fw/api_client.py     ← httpx, retry/backoff
      │   tasks.build_messages()     fw/tasks.py          ← system + user messages
      │   client.chat(messages)      fw/api_client.py     ← POST /v1/chat/completions
      │   tracker.record()           fw/quota.py          ← INSERT usage row
      │   tasks.extract_code()       fw/tasks.py          ← regex: ```fenced block```
      │   _validate() → tempfile     fw/runner.py
      │     validate_commands()      fw/validate.py       ← shlex.split, allow-list
      │   patches.make_patch()       fw/patches.py        ← .diff + _original + _patched
      └───────────────────────────────────────────────────────────────────────

      ┌── CLI provider path (allow_scarce: true) ─────────────────────────────
      │   cli_runner.run_cli()       fw/cli_runner.py
      │     messages_to_prompt()     fw/cli_runner.py     ← flatten to string
      │     subprocess.run(cmd,      ← stdin=DEVNULL, single attempt
      │       stdin=DEVNULL)
      │   tracker.record(0, 0)       fw/quota.py          ← increments request count
      │   tasks.extract_code()       fw/tasks.py
      │   _validate() → tempfile     fw/runner.py
      │     validate_commands()      fw/validate.py
      │   patches.make_patch()       fw/patches.py
      └───────────────────────────────────────────────────────────────────────

      _done() → runs/<run_id>.json   fw/runner.py         ← JSON of RunResult dataclass
```

### CLI command construction (CLI providers)

```python
# fw/cli_runner.py:run_cli()
parts = [command]
if subcommand:   parts.append(subcommand)       # e.g. "exec" for Codex
if prompt_flag:  parts += [prompt_flag, prompt] # e.g. "-p", PROMPT
                 parts += subprocess_flags       # trailing flags
else:            parts += subprocess_flags       # flags first
                 parts.append(prompt)            # prompt at end (Kiro)
```

Provider examples:
- Copilot: `copilot -p PROMPT -s --no-ask-user --no-auto-update`
- Kiro: `kiro-cli chat --no-interactive --output-format plain PROMPT`
- Grok: `grok -p PROMPT --output-format plain`
- Codex: `codex exec -p PROMPT`

### `fw_review` / `fw_apply` / `fw_discard` touch points

```
fw_review(run_id)
  patches.load_patch(run_id, state_dir)    fw/patches.py  ← reads state/patches/<id>.diff

fw_apply(run_id)
  runner.load_run(run_id, state_dir)       fw/runner.py   ← reads state/runs/<id>.json
  patches.apply_patch(run_id, file_path)   fw/patches.py  ← writes _patched content to file
  update state/runs/<id>.json              ← adds applied_at timestamp

fw_discard(run_id)
  patches.discard_patch(run_id)            fw/patches.py  ← deletes state/patches/<id>*
  update state/runs/<id>.json              ← adds discarded_at timestamp (record kept)

fw_report(state_dir)
  load_report(state_dir)                   fw/report.py   ← reads all state/runs/*.json
                                                            aggregates by provider:
                                                            total/ok/failed/applied/discarded/pending
                                                            tokens in/out
```

---

## Configuration

### `config/providers.toml`

Provider table. No secrets — keys live in `.env` only.

| Field | Type | Description |
|---|---|---|
| `kind` | `"api"` \| `"cli"` | Transport type |
| `billing` | `"none"` | Required; router refuses anything else |
| `enabled` | bool | Whether the provider is active |
| `trains_on_data` | bool \| `"unclear"` | Training policy |
| `max_privacy` | `"P0"` \| `"P1"` \| `"P2"` | Most permissive task sensitivity allowed |
| `rpd` / `rpm` | int | Requests per day/minute (0 = unlimited) |
| `base_url` | str | (API) OpenAI-compatible endpoint |
| `model` | str | (API) Default model ID |
| `api_key_env` | str | Env var name holding the API key |
| `command` | str | (CLI) Binary name |
| `binary_path` | str | (CLI) Absolute path to binary |
| `prompt_flag` | str | (CLI) Flag before prompt, e.g. `"-p"` |
| `subcommand` | str | (CLI) Subcommand before prompt, e.g. `"exec"` |
| `subprocess_flags` | list[str] | (CLI) Extra flags |
| `allow_scarce` | bool | (CLI) Requires `allow_scarce: true` in task |

### `config/policy.toml`

| Section | Key | Description |
|---|---|---|
| `[defaults]` | `sensitivity` | Default task privacy level (`"P0"`) |
| `[validation]` | `allow_prefixes` | Commands allowed in task `validate` list |
| `[paths]` | `external_allow` | Glob patterns for files that may go external |
| `[paths]` | `external_deny` | Files never sent externally (overrides allow) |

**Current `allow_prefixes`:** `python -m py_compile`, `python -m pytest`, `pytest -q`, `pytest --tb=short`, `ruff check`, `ruff format --check`, `node --check`, `bash -n`.

### `.env` keys

```
GROQ_API_KEY=...
OPENROUTER_API_KEY=...
CLOUDFLARE_API_KEY=...
CLOUDFLARE_ACCOUNT_ID=...
GEMINI_API_KEY=...
SAMBANOVA_API_KEY=...
OPENAI_API_KEY=...           # Codex CLI
COPILOT_GITHUB_TOKEN=...     # Copilot CLI
```

### State directory layout

```
state/                         # gitignored; default: ./state/
  usage.db                     # SQLite: quota counters (fw/quota.py)
  verify_cache.json            # {provider: latency_ms} — written by fw verify
  runs/
    <run_id>.json              # RunResult dataclass as JSON
  patches/
    <run_id>.diff              # unified diff (--- a/file / +++ b/file)
    <run_id>_original<ext>     # backup of original content
    <run_id>_patched<ext>      # patched content (what apply writes)
```

`run_id` format: `YYYYMMDDTHHmmSS_<task>`, e.g. `20261206T143022_docstrings`.

Run record fields (all stored in `state/runs/<run_id>.json`):
- `run_id`, `provider`, `status` (`ok`/`failed`/`refused`/`no_providers`)
- `files`, `patch_path`, `validation_passed`, `validation_output`
- `tokens_in`, `tokens_out`, `error`
- `applied_at` — ISO timestamp set by `fw apply` (optional)
- `discarded_at` — ISO timestamp set by `fw discard` (optional)

---

## Privacy Routing

| Task `sensitivity` | Numeric level | Allowed providers |
|---|---|---|
| `"normal"` / `"P2"` | 2 | All enabled providers |
| `"P1"` | 1 | `local_ollama` only (current router conservatism) |
| `"P0"` / `"sensitive"` / `"private"` | 0 | `local_ollama` only |
| *(unlabelled)* | — | Treated as P0 (strict default) |

CLI providers (Copilot, Kiro, Grok, Codex) are skipped unless `allow_scarce: true` is set in the task. This is independent of the privacy gate.

---

## Key Source Files

| File | Lines | Role |
|---|---|---|
| `fw/mcp_server.py` | ~100 | MCP server entry point, 5 tool functions |
| `fw/cli.py` | ~230 | CLI entry point, 8 subcommands |
| `fw/runner.py` | ~220 | Orchestration: route → call → validate → patch |
| `fw/router.py` | ~150 | Provider selection, secret scan gate, quota gate, `_score_provider()` (quota 0.7 + latency 0.3) |
| `fw/api_client.py` | — | httpx HTTP client, retry/backoff, ChatResult |
| `fw/cli_runner.py` | ~80 | CLI subprocess calls, command construction |
| `fw/verify.py` | ~110 | Health check: 10-token probe per enabled API + CLI provider; `save_verify_cache` / `load_verify_cache` |
| `fw/report.py` | ~75 | Aggregate run records: acceptance rate, tokens delegated |
| `fw/tasks.py` | — | Message building, code block extraction |
| `fw/patches.py` | ~64 | Diff storage, apply, discard |
| `fw/validate.py` | ~43 | Allow-listed command execution |
| `fw/quota.py` | — | SQLite usage counters, 90% safety margin |
| `fw/health.py` | ~58 | Circuit breaker: ban (AuthError/ModelError) and cooldown (QuotaError/etc.) |
| `fw/secrets_scan.py` | — | 9 compiled regex patterns from gitleaks |
| `config/providers.toml` | ~196 | Provider table (no secrets) |
| `config/policy.toml` | ~56 | Privacy defaults, validation allow-list |
