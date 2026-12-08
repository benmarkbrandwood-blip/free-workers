**Librarian type:** reference
**Status:** Current as of 2026-12-06. Update when providers.toml changes.

# Free Workers — Provider Reference

This document describes every provider in `config/providers.toml`: what it is,
its free-tier limits, its data policy, and exactly how the code will call it.
Update the "Code interface" section when the relevant module in `fw/` is built.

---

## How the system calls providers

There are two provider kinds: `api` and `cli`.

**API providers** (`kind = "api"`) are called via `fw/api_client.py`, which
sends an OpenAI-compatible chat-completion request over HTTP using `httpx`.
Every API provider exposes the same interface regardless of company:

```
POST {base_url}/chat/completions
Authorization: Bearer {env[api_key_env]}
Content-Type: application/json

{ "model": "...", "messages": [...], "max_tokens": ..., "temperature": 0.1 }
```

The client reads `base_url`, `model`, `api_key_env`, and rate-limit fields from
`providers.toml`. It retries on 429 and 5xx with exponential backoff, and raises
a clear named error on 401/403 (bad key) or connection failure.

**CLI providers** (`kind = "cli"`) are called via `fw/cli_runner.py`, which
launches a subprocess and captures stdout as the response. `stdin` is always
`DEVNULL`. Command construction uses four config fields:

```
[command, subcommand?, prompt_flag?, prompt] + subprocess_flags   # when prompt_flag is set
[command, subcommand?] + subprocess_flags + [prompt]              # when no prompt_flag
```

- `subcommand` — optional positional before the prompt (e.g. `"exec"` for Codex)
- `prompt_flag` — flag that immediately precedes the prompt (e.g. `"-p"`)
- `subprocess_flags` — extra flags (after the prompt when `prompt_flag` is set)

**Request pipeline** — every task goes through these steps in order before any
network call is made:

1. **Secret scan** (`fw/secrets_scan.py`) — the full task text (instructions,
   file paths, notes) is scanned against 9 compiled regex patterns sourced from
   gitleaks and detect-secrets. If any pattern matches, `SecretDetectedError` is
   raised immediately. The error message names the rule (e.g. `generic_prefixed_key`)
   but never the matched value. See `docs/Pre-send Secret Scan Regex Patterns.md`
   for the full pattern set and their sources.

2. **Router** (`fw/router.py`) — `pick_providers(task, providers, tracker)` builds
   an ordered candidate list by applying four filters in sequence:
   - Skip disabled providers.
   - Skip CLI providers unless `allow_scarce: true` is set in the task (they go through `cli_runner.py` and consume real quota from scarce free accounts).
   - **Privacy gate:** if `sensitivity` is anything other than `"normal"` (i.e.
     `"private"`, `"sensitive"`, or `"P0"`) only `local_ollama` is allowed.
   - **Quota gate:** providers at or above 90 % of their daily/minute limit are
     skipped (`QuotaTracker.can_proceed()`).
   - Remaining candidates are ordered by precedence: `only` (single provider, no
     fallback) → `task.prefer` → `task_routes` default for the task type (from
     `[task_routes]` in `config/providers.toml`, bench-derived) → composite score
     (0.7 × quota headroom + 0.3 × latency from `state/verify_cache.json`).

3. **API call** (`fw/api_client.py`) or **CLI call** (`fw/cli_runner.py`) — the
   first provider in the list is tried. On 429 or 5xx the client retries with
   backoff. On 401/403 it raises `AuthError` and the provider is skipped for
   the rest of the session.

---

## API providers

### local_ollama

**What it is:** The local Ollama server running on this machine, exposing an
OpenAI-compatible API on localhost. No data leaves the machine. No account
needed. Unlimited usage bounded only by GPU capacity.

**Free tier:** Unlimited. No quota tracking needed beyond GPU load awareness.

**Data policy:** Local only. `trains_on_data = false`. Safe for all sensitivity
levels (P0, P1, P2).

**Models available:**
- `llama3.1:8b` — default for tasks; fits in 8 GB VRAM
- `qwen3:4b-instruct` — fast fallback; lower VRAM
- `nomic-embed-text` — embeddings (Librarian use)
- `gemma:2b`, `gemma3:1b` — small fallbacks

**Code interface:**
```
base_url = http://localhost:11434/v1
api_key_env = (none — no Authorization header needed)
```
`api_client.py` skips the Authorization header if `api_key_env` is empty.
Before calling, acquire `~/.cache/llm-gpu.lock` (Librarian has priority).

**Key env:** None required.

---

### groq

**What it is:** Groq's cloud inference API (`api.groq.com`). Very fast
inference on custom LPU hardware. The `gsk_` API key identifies this provider.
Not to be confused with xAI's Grok CLI (see §grok_cli below).

**Free tier:** 1,000 requests/day, 200,000 tokens/day, 30 RPM, 8,000 TPM.
Reset time: not published — check `x-ratelimit-reset-requests` response header.
Verified 2026-12-05 against console.groq.com.

**Data policy:** `trains_on_data = false`. Groq Services Agreement §4.2
explicitly prohibits using inputs/outputs for training without customer
permission. Logs kept ≤30 days for reliability/abuse. Zero Data Retention
toggle available in Data Controls.

**Models (free tier):**
- `openai/gpt-oss-120b` (default) — 30 RPM, 1K RPD
- `openai/gpt-oss-20b` — 30 RPM, 1K RPD
- `qwen/qwen3.8-27b` — 30 RPM, 1K RPD

**Code interface:**
```
base_url = https://api.groq.com/openai/v1
api_key_env = GROQ_API_KEY
```
Standard OpenAI-compatible chat completion. Read actual limits from
`x-ratelimit-*` response headers rather than trusting the config numbers —
Groq's docs have a known ambiguity between Free and Developer plan tables.

**Key env:** `GROQ_API_KEY` — set in `.env`.

---

### openrouter_free

**What it is:** OpenRouter is a meta-API that routes to many underlying models.
Free-tier accounts (< 10 credits purchased) get access to `:free`-suffixed
model variants at no cost.

**Current status:** Disabled (2026-12-06). All current `:free` models return null content (thinking-only response). Re-enable when a working `:free` model is confirmed.

**Free tier (when re-enabled):** 50 requests/day, 20 RPM. Failed requests assumed to count toward the 50 (unverified). Verified 2026-12-05.

**Data policy:** `trains_on_data = "unclear"` — depends on the underlying
provider per model. Mitigation: keep the "free-model training" toggle OFF and
prompt logging OFF in account settings. With both off, OpenRouter only routes
to providers that do not train. Some `:free` models may then have no available
provider — treat that as "model unavailable", not an error to retry.

**Models:** Any model with a `:free` suffix, e.g.:
- `meta-llama/llama-3.1-8b-instruct:free`
- `mistralai/mistral-7b-instruct:free`
Append `:free` to any supported model slug. Available models rotate; check
openrouter.ai/models?free=true.

**Code interface:**
```
base_url = https://openrouter.ai/api/v1
api_key_env = OPENROUTER_API_KEY
```
OpenRouter accepts two additional optional headers that identify the caller —
useful for their internal dashboards but not required:
```
HTTP-Referer: free-workers/0.1
X-Title: free-workers
```
`api_client.py` should add these headers for OpenRouter calls. The router
identifies this provider by name and passes them through.

**Key env:** `OPENROUTER_API_KEY` — set in `.env`.

---

### gemini_free

**What it is:** Google's Gemini API, available free through Google AI Studio
for personal developer use.

**Free tier:** Exists for many models but per-model daily limits are not
published — they are shown per-project in AI Studio. Disabled until limits
are confirmed and set in providers.toml.

**Data policy:** `trains_on_data = true`. Free-tier content is used to improve
Google products, with possible human review. No Australia exemption. Terms
state "professional or business purposes, not for consumer use". Do not use
for sensitive, medical, or personal data under any circumstances.

**Models:** `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-2.5-flash-lite`
(and others; check AI Studio for current free-tier model list).

**Code interface:**
Google exposes an OpenAI-compatible endpoint:
```
base_url = https://generativelanguage.googleapis.com/v1beta/openai/
api_key_env = GEMINI_API_KEY
```
This endpoint is used exactly like any other API provider. Quota resets at
midnight Pacific time.

**Key env:** `GEMINI_API_KEY` — not yet set. Enable only after reading limits
from AI Studio and setting `rpd` in providers.toml.

---

### cloudflare

**What it is:** Cloudflare Workers AI — inference on Cloudflare's edge network.
No training on submitted data (explicit policy). Token verified active 2026-12-05.

**Free tier:** 10,000 Neurons/day on the Workers Free plan. A Neuron is
Cloudflare's compute unit; one text-generation request costs roughly 100–300
Neurons depending on model and length. Effective request budget: ~30–100/day.
Some models require the Workers Paid plan.

**Data policy:** `trains_on_data = false`. Cloudflare's data usage policy
states it does not use Workers AI customer content for model training.

**Models:** Prefixed with `@cf/`:
- `@cf/meta/llama-3.1-8b-instruct` (default)
- `@cf/qwen/qwen1.5-14b-chat-awq`
- Others — check developers.cloudflare.com/workers-ai/models/

**Code interface:**
```
base_url = https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1
api_key_env = CLOUDFLARE_API_KEY
account_id_env = CLOUDFLARE_ACCOUNT_ID
```
The account ID must be interpolated into the base URL before each request.
`api_client.py` reads `account_id_env` from config and substitutes it.

**Key env:** `CLOUDFLARE_API_KEY` and `CLOUDFLARE_ACCOUNT_ID` — both set in `.env`.

---

### sambanova

**What it is:** SambaNova Cloud free inference tier. 20 requests/day,
200,000 tokens/day, no payment method required (do not ever link one — the
free tier disappears the moment a payment method is attached).

**Free tier:** 20 req/day, 200K tokens/day. Small — treat as a last resort.

**Data policy:** `trains_on_data = "unclear"`. Training and automation terms
not found in readable form. Treat as P2 (public content only).

**Code interface:**
```
base_url = https://api.sambanova.ai/v1    # confirm from your API keys page
api_key_env = SAMBANOVA_API_KEY
```
Confirm the base URL in the SambaNova console before enabling.

**Key env:** `SAMBANOVA_API_KEY` — not yet set.

---

## CLI providers

CLI providers are called by `fw/cli_runner.py` using `subprocess.run`.
All CLI calls use:
- `stdin=subprocess.DEVNULL` — prevents hanging on interactive prompts
- `capture_output=True, text=True` — stdout is the response
- A `timeout` from config (default 180 s)
- Command constructed as `[command, subcommand?, prompt_flag?, prompt] + subprocess_flags` (or flags before prompt when no `prompt_flag`)

The runner logs the exit code and stderr on failure. If `returncode != 0` or
stdout is empty, the run is marked failed.

---

### github_copilot_cli

**What it is:** GitHub Copilot CLI — the standalone `copilot` binary (not the
deprecated `gh-copilot` extension, which was archived October 2025). Logged in
as benmarkbrandwood-blip. Version 1.0.121.

**Free tier:** 50 credits/month on Copilot Free (old "50 premium requests"
figure is outdated — now AI credits since 1 June 2026). The credit allowance
for Free is not published by GitHub. Conservative cap: 5 req/day. Measure the
credit meter in GitHub settings and raise this after observing usage.

**Data policy:** `trains_on_data = true` by default on Copilot Free. Opt out at
github.com/settings/copilot. Set `max_privacy = "P1"` only after opting out.

**Subprocess call:**
```python
["copilot", "-p", PROMPT, "-s", "--no-ask-user", "--no-auto-update"]
```
- `-p PROMPT` — single-turn, non-interactive
- `-s` — suppress stats and decoration; output only the response
- `--no-ask-user` — prevent agent from pausing for user input
- `--no-auto-update` — prevent mid-run self-update

No `--yes` flag exists. Without `--allow-tool` flags, all tool requests are
denied — suitable for answer-mode prompts (no file edits, no shell).

**Auth:** Set `COPILOT_GITHUB_TOKEN` env var (fine-grained PAT with Copilot
Requests permission), or run `copilot /login` once interactively first.

**Scarce provider:** Requires `allow_scarce: true` in the task request.
Show remaining quota before each call.

---

### codex_cli

**What it is:** OpenAI Codex CLI — an agentic coding assistant. Version 0.174.0,
installed at `~/.local/bin/codex`. Logged in as GPT-6-Luna. Free-tier status
unverified — run `codex doctor` before enabling.

**Free tier:** Unknown. Run `codex doctor` and check the OpenAI console for
free quota. If no free tier, this provider must be dropped.

**Data policy:** `trains_on_data = "unclear"` — depends on the OpenAI API
plan type. Verify before enabling.

**Subprocess call:**
```python
["codex", "exec", "-p", PROMPT]
```
The `exec` subcommand runs non-interactively and exits when done.

**Auth:** `OPENAI_API_KEY` env var, or via `codex login`.

**Scarce provider:** Requires `allow_scarce: true` in task request.

---

### kiro_cli

**What it is:** Kiro CLI — AWS/Amazon's agentic coding system. Version 3.8.2.
Multi-model (Claude Sonnet 4.5, Qwen3 Coder Next, DeepSeek 3.2 on free tier).
Spec-driven: plans requirements, creates tasks, then executes with verification.

**Free tier:** 50 credits/month, no credit card required. Credits do not roll
over. Student tier: 1,000 credits/month with university verification.

**Data policy:** `trains_on_data = true` by default. Opt out at Settings >
User > Application > Telemetry and Content. After opting out, treat as P1.
Inputs stored up to 60 days for abuse detection regardless of opt-out.

**Subprocess call:**
```python
["kiro-cli", "chat", "--no-interactive", "--trust-tools=web_search", PROMPT]
```
Kiro's headless mode is explicitly designed for CI/CD and scripting. The
`--no-interactive` flag prevents prompts. `--trust-tools=web_search` grants
real-time web search without opening up other tool permissions (file writes,
shell commands, etc.). Kiro runs in an isolated temp dir regardless, but the
scoped flag is an extra safety layer.

**Web search capability:** Kiro (Claude Sonnet 4.5 / Qwen3 Coder backend) has
real-time web access via a `web_search` tool. Use `"task": "web_search"` with
`"allow_scarce": true` and your query in `instructions`. Verified 2026-12-09:
returns live results with source URLs.

**Auth:** Via `kiro-cli` interactive login (already done). API key mode
available for headless environments — set `KIRO_API_KEY` env var.

**Scarce provider:** Requires `allow_scarce: true` in task request.

---

### grok_cli

**What it is:** xAI Grok Build CLI — xAI's (Elon Musk) agentic coding tool
running on the Grok 4.7 model. Version 2.0.13. Not to be confused with Groq
(the inference API, `api.groq.com`). Installed at `~/.local/bin/grok`.

**Free tier:** Unknown. Check the xAI console for allowance before enabling.
Conservative policy: treat as scarce until verified.

**Data policy:** `trains_on_data = "unclear"`. Verify at xAI's terms and
privacy policy before enabling. Treat as P2 (public content only) until
confirmed otherwise.

**Subprocess call:**
```python
["grok", "-p", PROMPT, "--output-format", "plain"]
```
- `-p / --single PROMPT` — single-turn, prints response to stdout and exits
- `--output-format plain` — plain text output (also supports json, stream-json)
- Add `--allow RULE` or `--deny RULE` for tool scoping
- `--permission-mode acceptEdits` — auto-accepts file edits without prompting

**Auth:** Already logged in interactively. For headless environments, use the
`GROK_API_KEY` or `XAI_API_KEY` env var (confirm env var name from `grok --help`).

**Scarce provider:** Requires `allow_scarce: true` in task request until free
quota is confirmed.

---

## Privacy routing summary

| Provider | max_privacy | Trains? | Notes |
|---|---|---|---|
| local_ollama | P0 | No | Only safe path for sensitive/private work |
| groq | P1 | No | Verified; no training by contract |
| openrouter_free | P1 | Unclear | Disabled — free models return null content; re-enable when working model confirmed |
| cloudflare | P1 | No | Explicit policy; account ID confirmed |
| kiro_cli | P1 | Yes (opt out) | Opt out first; 60-day abuse log regardless |
| github_copilot_cli | P1 | Yes (opt out) | Opt out first |
| gemini_free | P2 | Yes | Public content only; human review possible |
| sambanova | P2 | Unclear | Small quota; last resort |
| codex_cli | P2 | Unclear | Unverified until `codex doctor` run |
| grok_cli | P2 | Unclear | Unverified; disabled until free tier confirmed |

**Privacy levels:** P0 = sensitive (local only). P1 = private hobby project,
no training (or opted out). P2 = public or throwaway content only.
Default for unlabelled tasks: P0 (local only).

---

## Usage recording

Since free-tier limits are not always published (Cloudflare, Kiro, Copilot,
Grok), the router records every request in `state/usage.db` and notes when a
provider returns a 429 or quota error. When a limit is hit:
1. The provider's `rpd` in providers.toml is updated to the observed limit.
2. The run is marked `quota_hit` in the run log.
3. The router skips that provider for the rest of the day.

This replaces guessing at unpublished limits.
