# Project: Free Workers (v2)

Audience: Claude (or Claude Code), implementing and then using this project.
Purpose: Let Claude hand well-defined, low-risk work to free-tier AI APIs and free CLI agents, and to the local model shared with the Librarian, so Claude spends fewer tokens on routine work. Claude stays in charge: it writes the task, checks the result, and decides what is kept.

Hard constraint: this project must never cost money. Only free accounts and free quotas are used. No payment method is ever attached to any account used by this project.

Before implementing, read this document fully, check it will work in this environment, and ask the user before building anything.

Research basis: provider terms and similar open-source projects were checked on 5 December 2026. Free tiers change often, and several changed during 2026 (see section 4.3). Re-verify before use with `fw verify` (Phase 2).

---

## 1. Rules (read first)

### 1.1 Zero-cost rules
1. Use only providers and plans listed as "usable" in section 4. Everything in section 4.3 is excluded.
2. Never add a payment method, buy credits, top up, enable pay-as-you-go, set an "additional usage" budget, or start a paid trial on any account this project uses. Some free tiers only unlock with a card on file (for example Cerebras); those are excluded, not worked around.
3. When a free quota is exhausted, the worker stops and reports. It never falls back to a paid model. The only fallback is another free provider, the local model, or Claude doing the work.
4. Each provider entry in config must declare `billing = "none"`. The router refuses any provider that does not.
5. Use one account per provider. Do not create extra accounts, rotate keys across accounts, or otherwise get around limits. Several gateway projects do this; this project does not.

### 1.2 Data rules
1. Every task has a privacy level (section 5). Sensitive content goes only to the local model.
2. Treat as sensitive: research data, participant or student data, unpublished manuscripts, credentials, keys, anything from the user's employer, and anything marked confidential. If unsure, use the local model or let Claude do it.
3. Several free tiers allow the provider to train on, log, or have humans review prompts (section 4). Assume that is the case unless the table says otherwise.
4. Never put secrets in prompts, logs, or the repository. Keys live in environment variables or a `.env` file excluded from git. A secret scanner runs on every outgoing prompt.

### 1.3 Safety rules
1. Claude reviews all worker output. Nothing is committed or written over an existing file without review.
2. Workers never execute shell commands from model output. Only allow-listed validation commands run.
3. CLI agents run in a separate git worktree, never in the user's working tree, with the narrowest permissions the tool supports. Never pass blanket-approval flags (`--yolo`, `--allow-all`, `--dangerously-skip-permissions`, `--dangerously-bypass-approvals-and-sandbox`, `--trust-all-tools`).
4. Use each tool's documented non-interactive mode. Do not simulate keystrokes or hide automation.
5. Follow each provider's terms. NVIDIA's API trial, for example, is for testing and evaluation, not production.
6. If the user's employer or university restricts AI tool use for a task, stop and ask.

---

## 2. Relationship to the Librarian

The Librarian (local document index and context tool, at `/home/benbrandwood/Documents/dev/Librarian`, with the `librarian-mcp` server) and Free Workers are separate projects with a one-way relationship.

| Concern | Librarian | Free Workers |
|---|---|---|
| Owns | Doc index, summaries, search, INDEX.md, STATUS.md | Delegated task execution, provider routing, quotas |
| Reads | Project files | Librarian search results (read-only), target files for a task |
| Writes | Its own index | Patches and run logs in its own `state/` folder only |
| Model | Local Ollama | Free APIs, free CLIs, and the same local Ollama |

Integration points:
1. **Context packs.** Before building a worker prompt, Free Workers may call `librarian search <query>` (subprocess, read-only) to get the relevant file summary and line ranges. This keeps worker prompts small and focused, which matters because free tiers have low tokens-per-minute limits (Groq's free `gpt-oss-120b`, for example, allows 8K tokens per minute).
2. **Re-index after apply.** After Claude applies a patch, Free Workers runs `librarian index` (or tells Claude to) so the index stays current.
3. **Shared GPU.** Both projects use the same Ollama server on the 8 GB card. Loading a second model evicts the first. Rules:
   - Use the same default model as the Librarian (`llama3.1:8b`) where possible.
   - Take a lock file (`~/.cache/llm-gpu.lock`) around local calls so the two projects never load different models at once. Librarian indexing has priority.
4. Free Workers never writes to the Librarian's index or files.

---

## 3. What to delegate

### 3.1 Two output modes
Lessons from similar projects (section 9) show that letting outside models write files directly is the main source of damage. Use two modes:

- **Answer mode (default).** The worker returns text: an explanation, summary, review, draft, or proposed code block. Claude writes any file changes itself. This is the safest and works with every provider.
- **Patch mode.** The worker returns a unified diff (API workers) or edits files inside a scratch worktree (CLI agents). Free Workers captures the diff, validates it, and holds it for Claude to review. Use only for the mechanical tasks marked "patch" in 3.2.

### 3.2 Good tasks

| Task | Mode | Example |
|---|---|---|
| explain | answer | Explain a library function, an error message or a concept |
| summarise | answer | Summarise a public document or long log |
| review | answer | First-pass review of a diff for obvious bugs; Claude checks findings |
| research_current | answer | Look up current library or API changes (CLI agents with web search) |
| alternatives | answer | Three options for a name, approach or wording |
| tests_draft | answer | Draft unit tests from a stated behaviour |
| translate | answer | Translate a small snippet or doc between languages |
| docstrings | patch | Add docstrings and type hints, no logic change |
| rename | patch | Rename a symbol in one file |
| ui_style | patch | Change a colour, font, label or padding in GUI code |
| chart_style | patch | Change titles, labels, colours or legend in plotting code |
| format | patch | Formatting and boilerplate |

### 3.3 Bad tasks
- Architecture, design decisions, multi-file refactors, security-sensitive code.
- Anything involving sensitive data (section 1.2).
- Tasks that cannot be checked cheaply, or that have no clear acceptance check.
- Questions about this project's own design (Claude has the context; a worker does not).

Rule of thumb: delegate if the task fits in one prompt of about 2,000 tokens, touches at most one file, and can be checked by a command or a short diff read.

---

## 4. Providers (verified 5 December 2026)

Every limit below must be re-checked with `fw verify` and the provider's console before use. "Training" means the provider may use prompts and outputs to improve models, or have humans review them.

### 4.1 Usable free APIs

| Name | Free allowance | Card | Training / logging | Privacy level allowed | Notes |
|---|---|---|---|---|---|
| groq | Free plan. For `openai/gpt-oss-120b`, `gpt-oss-20b` and `qwen/qwen3.8-27b`: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD ([Groq rate limits](https://console.groq.com/docs/rate-limits)) | No (only needed to upgrade, per [Groq billing FAQ](https://console.groq.com/docs/billing-faqs)) | Does not retain inference inputs and outputs by default ([Your Data in GroqCloud](https://console.groq.com/docs/your-data)) | P1 | Best default for bulk work. Reads `retry-after` and `x-ratelimit-*` headers. Low TPM, so keep prompts small |
| openrouter_free | Model IDs ending `:free`: 20 RPM, 50 RPD. Failed attempts count ([OpenRouter free models](https://openrouter.ai/collections/free-models)) | No purchase needed | Per provider. Turn off training in account privacy settings so OpenRouter does not route to providers that train ([provider logging](https://openrouter.ai/docs/guides/privacy/provider-logging)) | P1 with training opt-out set; otherwise P2 | Do not buy the $10 credit that raises the cap to 1,000 RPD |
| nvidia_nim | Up to 40 RPM for most models, no per-token billing ([NVIDIA rate limits](https://build.nvidia.com/rate-limits)) | Account verification required | Trial terms: testing and evaluation only, no personal or confidential data, inputs and outputs may be collected to improve products ([NVIDIA API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf)) | P2 | Personal experiments only. Not for work content |
| gemini_api_free | Free tier on certain models; per-model limits shown in AI Studio ([Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)) | No | Unpaid use is used to improve Google products and humans may review it. Google says not to submit sensitive, confidential or personal information. EEA, UK and Swiss users are treated differently; Australia is not ([Gemini API terms](https://ai.google.dev/gemini-api/terms)) | P2 | Good for long, public documents |
| cloudflare_ai | 10,000 Neurons per day on Workers Free ([Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)) | No | Check current terms | P2 until checked | Some heavy models now return 403 on the free plan ([changelog](https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/index.md)). Optional |
| local_ollama | Unlimited, limited by the 8 GB GPU | n/a | Nothing leaves the machine | P0, P1, P2 | Shared with the Librarian (section 2) |

### 4.2 Usable free CLI agents

| Name | Free allowance | Non-interactive use | Training | Privacy level | Notes |
|---|---|---|---|---|---|
| copilot_cli | Copilot Free: an undisclosed monthly allowance of GitHub AI Credits, auto model selection only; the CLI is included ([Copilot plans](https://docs.github.com/en/copilot/get-started/plans)). Credits reset on the 1st of each month UTC ([billing](https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/billing)) | `copilot -p "..." -s --no-ask-user --allow-tool='write(path)'`, `--output-format json` ([programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)) | Since 24 April 2026, Free interactions may train GitHub models unless you opt out ([Copilot policies](https://docs.github.com/en/copilot/how-tos/manage-your-account/manage-policies)) | P2, or P1 after opting out | Only for people without org-provided Copilot. Never set an additional-usage budget. Scarce: opt-in only |
| antigravity_agy | Free individual plan: weekly baseline quota, Gemini 4 Hydrogen, CLI included ([Antigravity plans](https://antigravity.google/docs/plans/)) | `agy -p "..." --output-format json --sandbox --print-timeout 10m` ([headless mode](https://antigravity.google/docs/cli/headless)) | Google consumer terms; assume training | P2 | Headless runs soft-deny actions they cannot get approval for and still exit 0. Always check stderr and the diff |
| codex_cli | Codex is included in ChatGPT Free; limits are not published, check with `/status` ([OpenAI Help Center](https://help.openai.com/en/articles/11369540-using-codex)) | `codex exec -s read-only "..."`, `--output-last-message`, `--output-schema` | On by default for Free; turn off "Improve the model for everyone" ([data controls FAQ](https://help.openai.com/en/articles/7730893-data-controls-faq)) | P2, or P1 after opting out | Use read-only for answer mode. Known Windows sandbox bugs; Linux is fine |
| kiro_cli | Kiro Free: 50 credits per month, no add-on credits on Free ([Kiro pricing](https://kiro.dev/pricing/), [billing](https://kiro.dev/docs/cli/billing/)) | `kiro-cli chat --no-interactive --trust-tools=read_file,grep_search "..."` ([headless](https://kiro.dev/docs/cli/headless/)) | Check terms | P2 | Small allowance; use for occasional reviews |
| opencode_zen_free | Free Zen models, available for a limited time ([OpenCode Zen](https://www.open-code.ai/en/docs/zen)) | `opencode run "..."` ([CLI docs](https://dev.opencode.ai/docs/cli)) | Prompts on free models may be used to improve the model | P2 | Model list changes often |
| kilo_auto_free | `kilo-auto/free` routes to free models ([Kilo free docs](https://kilo.ai/docs/getting-started/using-kilo-for-free)) | Not documented on that page; check `kilo --help` | May route to providers that log and train, including NVIDIA's trial endpoints | P2 | Optional |

### 4.3 Excluded (do not use)

| Option | Why excluded |
|---|---|
| Cerebras | No ongoing free tier. The $5 trial needs a verified payment method ([Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits)) |
| Mistral API | Free mode includes only the Vibe allowance. API calls return code 2314 without pay-as-you-go ([Mistral error glossary](https://docs.mistral.ai/resources/error-glossary), [billing](https://docs.mistral.ai/admin/billing-usage)). Many third-party lists still show an old free tier |
| Gemini CLI with a personal Google login | Stopped on 18 June 2026 for free and consumer accounts ([Kunavo summary of Google's notice](https://kunavo.com/guides/gemini-cli-quota)). Use Antigravity instead |
| Qwen Code free OAuth | Discontinued on 15 April 2026 ([Qwen Code weekly update](https://qwenlm.github.io/qwen-code-docs/en/blog/updates/weekly-update-2026-04-16/)) |
| GitHub Models | Retired on 30 July 2026 ([GitHub Models docs](https://docs.github.com/en/github-models)) |
| Hugging Face Inference Providers | No included monthly credits for free users ([HF pricing](https://huggingface.co/docs/inference-providers/pricing)) |
| Perplexity API | Paid only. Removed from the earlier draft |
| Any "$X credit with card" trial | Breaks the zero-cost rule |
| OpenRouter $10 top-up | Breaks the zero-cost rule |

### 4.4 Provider config schema (`config/providers.toml`)
```toml
[groq]
kind = "api"                     # api | cli | local
base_url = "https://api.groq.com/openai/v1"
model = "openai/gpt-oss-120b"
api_key_env = "GROQ_API_KEY"
billing = "none"                 # required; router refuses anything else
rpm = 30
rpd = 1000
tpm = 8000
tpd = 200000
quota_window = "day"             # minute | day | week | month
privacy_max = "P1"               # highest privacy level allowed (P0 most sensitive)
trains_on_data = false           # true | false | "unknown"
last_verified = "2026-12-05"
notes = "Free plan. No card."
```
CLI entries add `command`, `args_template`, `allowed_tools`, `timeout_s`, and `scarce = true` for tight allowances (Copilot, Kiro).

---

## 5. Privacy levels

| Level | Meaning | Allowed providers |
|---|---|---|
| P0 | Sensitive: research, student, participant, employer, unpublished, credentials | local_ollama only |
| P1 | Private but not sensitive: the user's own hobby code and notes | local_ollama, groq, openrouter_free (training opt-out on), codex_cli and copilot_cli only after training opt-out is confirmed |
| P2 | Public or throwaway: open-source code, public docs, generic questions | Any usable provider |

Defaults: a task with no level is treated as P0. A file path list in `config/policy.toml` sets the default level per folder (for example `~/work/**` is P0, `~/hobby/**` is P1). Claude may lower the level only with a reason recorded in the run log.

---

## 6. Architecture

```
free-workers/
  config/
    providers.toml       # provider table (no secrets)
    policy.toml          # privacy defaults by path, command allow-list, deny patterns
  fw/
    __init__.py
    api_client.py        # OpenAI-compatible HTTP client (httpx)
    cli_runner.py        # runs allow-listed CLI agents in a worktree
    router.py            # chooses providers by privacy, quota, health
    health.py            # circuit breaker, cooldowns, content validation
    quota.py             # usage counters per provider and window (SQLite)
    context.py           # optional read-only Librarian lookups
    tasks.py             # task templates
    validate.py          # allow-listed checks
    patches.py           # worktrees, diffs, apply, revert
    secrets_scan.py      # blocks prompts containing keys or credentials
    cli.py               # fw run | review | apply | discard | status | verify | report
    mcp_server.py        # optional, few tools only
  state/                 # gitignored
    usage.db
    runs/
    patches/
    worktrees/
  tests/
  .env.example
  README.md
```

### 6.1 Interface choice: CLI first, MCP optional
Claude Code's own docs say MCP tool definitions take up context and recommend CLI tools where available ([Claude Code costs](https://code.claude.com/docs/en/costs)). PAL MCP server makes the same point and disables most of its tools by default. So:
- The primary interface is the `fw` command, which Claude calls through its shell tool.
- An MCP server is optional, exposes at most five tools, and keeps descriptions short.
- A Claude Code subagent file (`.claude/agents/free-worker.md`) with `model: haiku` and only the `Bash` tool can wrap `fw` calls, so even the orchestration overhead runs on the cheapest Claude model and stays out of the main context ([Claude Code subagents](https://code.claude.com/docs/en/sub-agents)).

### 6.2 Task request
```json
{
  "task": "docstrings",
  "mode": "patch",
  "files": ["src/plot.py"],
  "line_range": [10, 60],
  "instructions": "Add Google-style docstrings. Do not change code.",
  "privacy": "P1",
  "validate": ["python -m py_compile src/plot.py", "ruff check src/plot.py"],
  "prefer": ["groq", "local_ollama"],
  "allow_scarce": false,
  "max_output_tokens": 1500,
  "context_query": "plot module axis helpers"
}
```

### 6.3 Result
```json
{
  "run_id": "2026-12-05T17-02-11_docstrings",
  "provider": "groq",
  "model": "openai/gpt-oss-120b",
  "status": "ok",
  "mode": "patch",
  "patch": "state/patches/2026-12-05T17-02-11_docstrings.diff",
  "answer": null,
  "validation": {"passed": true, "output_tail": ""},
  "tokens_in": 900,
  "tokens_out": 420,
  "attempts": [{"provider": "groq", "status": "ok", "ms": 1840}],
  "quota_left": {"groq": "974/1000 today"},
  "notes": "One function skipped: behaviour unclear."
}
```
Output to Claude is capped (default 4,000 characters for answers, diff size limit for patches). Long outputs are written to `state/runs/` and Claude gets a summary plus the path, following agy-bridge's output cap.

---

## 7. Implementation phases

Each phase ends with its tests passing before the next begins. Report to the user after each phase.

### Phase 1: Skeleton, config and the cost guard
- Create the layout, `pyproject.toml` (Python 3.10+, `httpx`, `tomli`, `pytest`, `ruff`), `.gitignore` for `state/` and `.env`, and `.env.example`.
- Load `providers.toml` and `policy.toml`. Refuse to start if any enabled provider lacks `billing = "none"`.
- `fw providers` lists providers, whether keys are set (never print keys), privacy level, scarce flag and `last_verified` age. Warn if older than 30 days.
- Tests: config loads; a provider without `billing = "none"` is rejected; a missing key is reported clearly.

### Phase 2: API client and `fw verify`
- `api_client.py`: chat completion for any OpenAI-compatible endpoint, with timeouts, retry with backoff on 429 and 5xx that honours `retry-after`, and a clear auth error.
- Record rate-limit headers when present (Groq's `x-ratelimit-remaining-requests` reports the daily requests left).
- `fw verify` sends one tiny harmless prompt to each enabled provider, records success, latency and any limit headers, and updates `last_verified`. It never runs automatically on a schedule, because probes use quota (a lesson from free-coding-models).
- Test with local Ollama first, then Groq.

### Phase 3: Quota, health and circuit breaker
- `quota.py`: count requests and tokens per provider per window in SQLite. Stop at 90 percent of each configured limit. For CLIs with unpublished quotas, start with conservative caps (Copilot 10 calls per month, Kiro 10, agy 20 per week) and adjust from experience.
- `health.py`, adapted from LiteLLM, MoreToken and openclaw-free-routing:
  - On 429: cool down that provider for `retry-after`, or 60 seconds if missing, doubling on repeats up to an hour.
  - On 401 or 403: disable the provider for the day and tell the user (likely a key problem or a plan change).
  - On 404 or 410 for a model: mark the model retired and tell the user; free models disappear without notice.
  - Circuit breaker per provider: closed, open after 3 failures in 10 minutes, half-open after cooldown.
- Content validation: a 200 response that is empty, truncated, refuses, or does not match the requested format counts as a failure (from free-coding-models' router v2).
- Tests: simulated 429s trigger cooldown; an empty 200 is treated as failure; quota exhaustion stops calls.

### Phase 4: Router, privacy and secret scanning
- Inputs: task request plus provider state. Output: ordered provider list.
- Filters, in order: `billing = "none"`; privacy level allowed; not cooling down or over quota; scarce providers only if `allow_scarce`; task kind supported (CLI agents for research_current and repo-aware tasks, APIs for text).
- Order: the request's `prefer` list, then local for P0, then Groq, then the others by recent success rate and latency (a simple version of openclaw-free-routing's score).
- No silent substitution across privacy levels, and no fallback to anything paid. If nothing is eligible, return `status = "no_provider"` and Claude does the task (claude-architect's "fail closed").
- `secrets_scan.py` blocks prompts containing API key patterns, private key headers, `.env` content or passwords.
- Tests: a P0 task never reaches an external provider; a prompt containing a fake key is blocked; an exhausted provider is skipped.

### Phase 5: Tasks, context packs, validation and patches
- Task templates (section 8). Each sends only the requested file or line range, plus at most one short Librarian context pack (`context.py`, optional).
- Answer mode: return the text, capped.
- Patch mode for APIs: ask for a unified diff only; apply it to a copy in a worktree with `git apply --check`; reject diffs touching files or lines outside the request.
- `validate.py` runs only commands matching the allow-list in `policy.toml` (for example `python -m py_compile`, `ruff check`, `pytest -q <path>`, a headless chart render with `MPLBACKEND=Agg`). Free Workers reruns validation itself and never trusts a worker's claim that tests pass (from claude-architect).
- On validation failure: retry once with the error. If it fails again, discard and report to Claude.
- Tests: a broken patch is rejected and nothing in the user's tree changes; an out-of-scope edit is rejected.

### Phase 6: CLI agents
- `cli_runner.py` creates a git worktree under `state/worktrees/<run_id>` on a throwaway branch, runs the agent there, captures `git diff`, and removes the worktree after review.
- Per-tool invocation, with no blanket-approval flags:

| Tool | Answer mode | Patch mode |
|---|---|---|
| copilot_cli | `copilot -p "<prompt>" -s --no-ask-user --deny-tool='shell' --output-format json` | add `--allow-tool='write(<file>)'` and `--add-dir=<worktree>` |
| antigravity_agy | `agy -p "<prompt>" --output-format json --sandbox --print-timeout 10m` | allow writes only through `permissions.allow` rules scoped to the worktree |
| codex_cli | `codex exec -s read-only --output-last-message <file> "<prompt>"` | `codex exec -s workspace-write` inside the worktree |
| kiro_cli | `kiro-cli chat --no-interactive --trust-tools=read_file,grep_search "<prompt>"` | not used for patches at first |
| opencode_zen_free | `opencode run "<prompt>"` | not used for patches at first |

- Check flags against each tool's `--help` at build time, because they change. Record the CLI version in each run log.
- Gotchas found in research:
  - agy headless soft-denies actions and still exits 0. Check stderr for denial notices and treat an empty diff in patch mode as failure.
  - Some CLIs wait for stdin when there is no TTY. Pipe an empty stdin (`stdin=subprocess.DEVNULL`).
  - Set a hard timeout per run (default 10 minutes) and kill the process group on timeout (agy-bridge escalates from SIGTERM to SIGKILL).
  - Disable auto-update during runs where supported (`--no-auto-update` for Copilot) so behaviour does not change mid-session.
- Scarce tools (Copilot, Kiro) need `allow_scarce: true` and show the remaining estimate before running.
- Tests: in a scratch repository, each installed CLI answers a trivial prompt; a patch-mode run produces a diff only inside the worktree.

### Phase 7: Claude integration
- `fw run <request.json>`, `fw review <run_id>`, `fw apply <run_id>`, `fw discard <run_id>`, `fw status`, `fw report`.
- `fw apply` re-checks that the target file has not changed since the run (hash check), applies the patch, then runs `librarian index` if available.
- Add the subagent file `.claude/agents/free-worker.md` (`model: haiku`, tools: `Bash`) whose only job is to build the request, call `fw`, and return the short result.
- Add the working rules in section 10 to `CLAUDE.md`. Keep that section under 25 lines; Claude Code recommends a `CLAUDE.md` under 200 lines overall.
- Optional MCP server with `fw_run`, `fw_review`, `fw_apply`, `fw_discard` and `fw_status` only.

### Phase 8: Measurement
- Log per run: task, provider, model, privacy level, tokens, time, and whether the result was accepted unchanged, edited or discarded.
- `fw report` (weekly): runs by provider, acceptance rate by task type, quota use, failures by cause, and estimated Claude tokens saved (the estimated size of the work Claude would otherwise have produced, minus the tokens Claude spent writing the request and reviewing the result).
- If a task type's acceptance rate drops below 60 percent over 10 or more runs, stop delegating it.

---

## 8. Task templates

Common rules:
- Temperature 0.1 to 0.2.
- System prompt: "Do only what is asked. If unsure, reply UNCLEAR and stop. Output only the requested format."
- Answer mode asks for plain text under N words. Patch mode asks for a single unified diff and nothing else.
- Include only the target file or line range, plus at most one Librarian context pack of up to 800 tokens.

| Task | Mode | Validation |
|---|---|---|
| explain, summarise, translate | answer | Length check, not empty, not a refusal |
| review | answer | Claude checks each finding before acting |
| research_current | answer (CLI) | Must include source URLs; Claude spot-checks one |
| alternatives | answer | None; Claude chooses |
| tests_draft | answer | Claude saves the tests, then runs them |
| docstrings, format | patch | compile, lint, and diff contains no logic changes (AST comparison ignoring docstrings) |
| rename | patch | compile, tests |
| ui_style | patch | compile, optional headless import |
| chart_style | patch | Run the script with `MPLBACKEND=Agg` and save the figure |

---

## 9. Lessons from similar projects

| Project | What it does | What this plan takes from it |
|---|---|---|
| [PAL MCP server](https://github.com/BeehiveInnovations/pal-mcp-server) (Apache 2.0) | MCP server linking Claude Code to many models and to other CLIs through `clink` subagents | Run delegates in a separate context and return only final results. Enable few tools, because tool descriptions use context |
| [agy-bridge](https://github.com/sshahzaiib/agy-bridge) | MCP bridge from Claude Code to Antigravity CLI | Output cap, aligned timeouts, kill on timeout, and a "strict" failure mode. Its default of skipping permissions is not copied |
| [claude-architect](https://github.com/PyModel/claude-architect) | Claude Code delegates to untrusted CLIs in isolated worktrees, freezes output, then verifies independently | Worktrees, rerunning verification yourself, implementers never approve their own work, and failing closed instead of silently swapping tools |
| [gemini-gpt-hybrid](https://github.com/oesoll/gemini-gpt-hybrid) | Subagents that route to Gemini or GPT | Its "soft mode" (outside models analyse, Claude writes) became this plan's default answer mode. Its "hard mode" warning about overwritten work supports using worktrees |
| [costsaver006](https://github.com/mertcandanzz/costsaver006) | Claude Code plugin sending simple read-only questions to Gemini or Ollama CLIs | Trigger and exclude phrases for auto-delegation, fallback to Claude on any failure, and usage statistics. It estimates about 500 tokens saved per query, which is a guess, not a measurement |
| [free-coding-models](https://github.com/vava-nessa/free-coding-models) (MIT) | Finds and benchmarks free coding models across about 22 providers, with a local router | "Free" is per provider and model, not per provider. A 200 with junk counts as a failure. Probes use quota. Pause on 429 |
| [LiteLLM Router](https://docs.litellm.ai/docs/routing) | Production router with cooldowns, retries, fallbacks and daily limits | Cooldown on 429, per-deployment daily limits (`rpd`, `tpd`), and priority ordering. Use it later if the home-made router outgrows itself |
| [MoreToken](https://github.com/Ai-Kota/MoreToken) (MIT) | Free-first gateway with paid fallback | 60-second cooldown on 429 and a long ban on 401/403. Its paid fallback and multi-key rotation are deliberately not copied |
| [openclaw-free-routing](https://github.com/vex03tokyojapan-cmyk/openclaw-free-routing) (MIT) | Scores free models on latency, success and remaining budget | Simple scoring and a circuit breaker. Its warning that free models return 410 when retired, and that quotas reset unpredictably |
| [Claude Code Router](https://github.com/musistudio/claude-code-router) (MIT) | Local gateway that swaps Claude Code's back-end model | Not copied: replacing Claude's own model is a different goal. Noted as an alternative for the user |
| [Zenn article on delegating to Codex and Gemini](https://zenn.dev/tbnet/articles/claude-code-delegating-to-codex-and-gemini?locale=en) | Practical guide to calling other CLIs from Claude Code's shell | Start read-only, add timeouts, check exit codes, use structured output (`--output-schema`), and guard against stdin hangs. It reports no measured token savings |
| [Claude Code docs](https://code.claude.com/docs/en/costs) | Official cost guidance | Use Haiku subagents for simple work, hooks to trim output, CLIs over MCP, and a short `CLAUDE.md` |

What nobody had solved, and this plan adds:
1. A hard zero-cost guarantee. Every gateway project found allows paid fallback or card-backed trials.
2. Privacy levels tied to each provider's training terms.
3. Integration with a local doc index (the Librarian) to keep free-tier prompts small.
4. Measured savings, because no project reported real numbers.

---

## 10. Working rules for CLAUDE.md

```
## Free Workers
- For small, single-file, checkable tasks (explain, summarise, review, docstrings,
  rename, ui_style, chart_style, format), use the free-worker subagent or `fw run`.
- Never delegate design, multi-file changes, security code, or anything sensitive.
- Set privacy: P0 for work, research, student or unpublished material (local only).
- Prefer answer mode. Use patch mode only for mechanical edits.
- Run `fw status` first. If no free provider is available, do the task yourself.
- Always `fw review` before `fw apply`. Run tests after applying.
- If a worker fails twice, do the task yourself. Do not retry further.
- Use scarce providers (Copilot, Kiro) at most once per session unless the user asks.
- Never add payment details, top up, or enable paid usage on any provider.
- After applying, make sure the Librarian index is refreshed.
```

---

## 11. System compatibility notes (checked 2026-12-05 by the user's Claude)

### Confirmed working
- Python 3.10.12 via the ESP-IDF virtualenv. Create a dedicated `.venv` for this project rather than sharing the ESP-IDF one.
- Ollama 0.23.0 on localhost:11434 with `llama3.1:8b` (default local model), `qwen3:4b-instruct` (fast option), `nomic-embed-text` (Librarian embeddings), `gemma:2b` and `gemma3:1b`.
- RTX 4060 Laptop GPU, 8 GB VRAM, about 7.5 GB free.
- httpx 0.28.1 installed.
- The Librarian at `/home/benbrandwood/Documents/dev/Librarian` with `librarian-mcp`.

### Install before work begins
- `ruff`, `pytest`, `tomli` (Python 3.10 has no `tomllib`). Add them to `pyproject.toml`.

### Needs attention
- **Copilot CLI:** the old `gh copilot` extension is not the current tool. Install the standalone Copilot CLI with `npm install -g @github/copilot` (needs Node.js 22 or later) ([install guide](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli)). Upgrading `gh` (v2.4.0 from 2022) is still sensible but no longer required for Copilot. Confirm the user's GitHub account is on Copilot Free, not an org licence, and opt out of training in Copilot settings if P1 use is wanted.
- **Codex CLI:** `npm install -g @openai/codex`, sign in with a ChatGPT Free account, and turn off "Improve the model for everyone" for P1 use.
- **Antigravity CLI:** install `agy` per Google's instructions and sign in with a personal Google account.
- **API keys:** create free Groq, OpenRouter and (optionally) NVIDIA and Gemini API keys without adding payment methods, and put them in `.env`. In OpenRouter, turn off training in privacy settings.
- **Perplexity:** removed. It has no free API.
- **sqlite-vec:** not needed here; only the Librarian uses vectors.

---

## 12. Risks

| Risk | Mitigation |
|---|---|
| A free tier changes, shrinks or ends (several did in 2026) | Config-driven providers, `fw verify`, `last_verified` warnings, local fallback |
| Accidental cost | `billing = "none"` guard, no payment methods on accounts, no paid fallback, no budgets |
| Data leakage or training on private content | Privacy levels, path defaults, secret scanner, local-only P0 |
| Bad output | Narrow tasks, answer mode by default, validation rerun by Free Workers, Claude review |
| CLI agent damages files | Worktrees, scoped permissions, no blanket flags, hash check before apply |
| Terms breaches | One account per provider, documented interfaces, NVIDIA trial for evaluation only, ask the user about employer policy |
| GPU contention with the Librarian | Shared lock file, same default model, Librarian priority |
| Over-engineering | Build Phases 1 to 5 with Groq and local Ollama only, use for a week, then decide on CLIs |

---

## 13. Order of work

1. Phases 1 and 2 with local Ollama, then Groq.
2. Phases 3 to 5. Answer mode first, then patch mode for docstrings and ui_style.
3. Use for a week on trivial P1 and P2 tasks and read `fw report`.
4. Phase 6, starting with one CLI (Antigravity or Codex in read-only answer mode).
5. Phases 7 and 8.

---

## 14. References

- Groq rate limits: https://console.groq.com/docs/rate-limits
- Groq billing FAQ: https://console.groq.com/docs/billing-faqs
- Groq data handling: https://console.groq.com/docs/your-data
- OpenRouter free models: https://openrouter.ai/collections/free-models
- OpenRouter provider logging: https://openrouter.ai/docs/guides/privacy/provider-logging
- NVIDIA NIM rate limits: https://build.nvidia.com/rate-limits
- NVIDIA API Trial Terms: https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf
- Gemini API rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
- Gemini API terms: https://ai.google.dev/gemini-api/terms
- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- Cloudflare free-plan model change: https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/index.md
- Cerebras rate limits and trial: https://inference-docs.cerebras.ai/support/rate-limits
- Mistral error glossary: https://docs.mistral.ai/resources/error-glossary
- Mistral billing: https://docs.mistral.ai/admin/billing-usage
- Gemini CLI change summary: https://kunavo.com/guides/gemini-cli-quota
- Qwen OAuth discontinuation: https://qwenlm.github.io/qwen-code-docs/en/blog/updates/weekly-update-2026-04-16/
- GitHub Models retirement: https://docs.github.com/en/github-models
- Hugging Face pricing: https://huggingface.co/docs/inference-providers/pricing
- Copilot plans: https://docs.github.com/en/copilot/get-started/plans
- Copilot billing for individuals: https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/billing
- Copilot CLI programmatic reference: https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference
- Copilot CLI install: https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli
- Copilot training policy: https://docs.github.com/en/copilot/how-tos/manage-your-account/manage-policies
- Antigravity plans: https://antigravity.google/docs/plans/
- Antigravity headless mode: https://antigravity.google/docs/cli/headless
- Codex with ChatGPT plans: https://help.openai.com/en/articles/11369540-using-codex
- OpenAI data controls: https://help.openai.com/en/articles/7730893-data-controls-faq
- Kiro pricing: https://kiro.dev/pricing/
- Kiro CLI billing: https://kiro.dev/docs/cli/billing/
- Kiro headless: https://kiro.dev/docs/cli/headless/
- OpenCode Zen: https://www.open-code.ai/en/docs/zen
- OpenCode CLI: https://dev.opencode.ai/docs/cli
- Kilo free models: https://kilo.ai/docs/getting-started/using-kilo-for-free
- Claude Code subagents: https://code.claude.com/docs/en/sub-agents
- Claude Code costs: https://code.claude.com/docs/en/costs
- PAL MCP server: https://github.com/BeehiveInnovations/pal-mcp-server
- agy-bridge: https://github.com/sshahzaiib/agy-bridge
- claude-architect: https://github.com/PyModel/claude-architect
- gemini-gpt-hybrid: https://github.com/oesoll/gemini-gpt-hybrid
- costsaver006: https://github.com/mertcandanzz/costsaver006
- free-coding-models: https://github.com/vava-nessa/free-coding-models
- LiteLLM routing: https://docs.litellm.ai/docs/routing
- MoreToken: https://github.com/Ai-Kota/MoreToken
- openclaw-free-routing: https://github.com/vex03tokyojapan-cmyk/openclaw-free-routing
- Claude Code Router: https://github.com/musistudio/claude-code-router
- Zenn delegation article: https://zenn.dev/tbnet/articles/claude-code-delegating-to-codex-and-gemini?locale=en
