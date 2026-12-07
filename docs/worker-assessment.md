# Free Worker Assessment

**Last tested:** 2026-12-06 · Task: `docstrings` on a 38-line Python utility file

All results are based on empirical runs; quality is judged on docstring accuracy, type annotation precision, and whether the output requires editing before applying.

---

## Quick Reference

| Provider | Kind | Quota | Quality | Reliable | Best for |
|---|---|---|---|---|---|
| `gemini_free` | API | unlimited | ★★★★★ | Yes | All tasks — primary choice |
| `kiro_cli` | CLI | 45/day | ★★★★½ | Yes | Docstrings, modern Python syntax |
| `grok_cli` | CLI | unlimited | ★★★★½ | Mostly | Docstrings, natural descriptions |
| `groq` | API | 900/day | ★★★★ | Yes | Small code files only |
| `cloudflare` | API | unlimited | ★★★½ | Yes | Fallback when Gemini is slow |
| `github_copilot_cli` | CLI | 4/day | ★★★½ | Yes | Emergency fallback only |
| `local_ollama` | API | unlimited | Unknown | Slow | P0/P1 sensitive tasks only |
| `codex` | CLI | — | — | Disabled | Requires paid OpenAI key |

---

## Detailed Assessments

### `gemini_free` — Gemini Free Tier (API)
**Status:** Enabled, verified working  
**Quota:** Unlimited (rate-limited; not measured yet)  
**Needs:** `GEMINI_API_KEY` in `.env`

**Strengths:**
- Best output quality of all tested providers
- Uses modern `int | float` union types — no imports needed
- Docstring `Args` include example values (e.g. `"e.g., '1.5 GB'"`)
- Complete output — no truncation observed

**Weaknesses:**
- Quota cap unknown (need to monitor)

**Observed output style:** `int | float` unions, explicit examples in Returns, Google-style.

**Use for:** `docstrings`, `rename`, probably all task types. Default first choice.  
**Avoid:** Nothing confirmed.

---

### `kiro_cli` — Kiro CLI (CLI)
**Status:** Enabled, verified working  
**Quota:** 45/day  
**Needs:** `kiro-cli` binary installed; privacy opt-out in Settings > User > Application > Telemetry (uncheck Data Sharing)

**Strengths:**
- Very high quality output
- Uses `int | float` modern syntax with no extra imports
- Descriptions are behaviour-focused ("returns hours and minutes when...")
- Includes formulas in Returns (e.g. `a + (b - a) * t` for lerp)

**Weaknesses:**
- Trains on data by default — requires opt-out before using for non-public code
- 45/day limit shared across all tasks
- Occasionally adds an extra blank line after the module docstring

**Observed output style:** `int | float` unions, behaviour-first descriptions, no imports.

**Use for:** `docstrings` on public code (P2). Second best overall.  
**Avoid:** Any P1/P0 task until training opt-out is confirmed.

---

### `grok_cli` — Grok CLI (CLI)
**Status:** Enabled, Grok 4.7 confirmed working  
**Quota:** Unlimited  
**Needs:** `grok` binary installed  

**Strengths:**
- Unlimited quota
- Excellent natural-language descriptions ("restrict a value to an inclusive range" for `clamp`)
- No unsolicited imports
- Includes mathematical formulas in Returns

**Weaknesses:**
- One `python -m py_compile` validation failure observed on first run — possibly intermittent, second run clean. Root cause not yet confirmed.
- Free tier / training policy unverified — treat as P2 only until confirmed

**Observed output style:** Plain `float` types, prose-heavy Returns descriptions, no imports added.

**Use for:** `docstrings` without strict validation. Run with validation; if it fails once, retry.  
**Avoid:** Tasks needing guaranteed first-try success in automated pipelines.

---

### `groq` — Groq API
**Status:** Enabled, verified working  
**Quota:** 900/day, 27/min  
**Needs:** `GROQ_API_KEY` in `.env`  
**Model:** `openai/gpt-oss-120b`

**Strengths:**
- Fast response
- Decent type annotations
- 900/day — highest API quota of the bunch

**Weaknesses:**
- **Sensitive to system prompt phrasing** — over-instrumented prompts (emphasis capitals, "MUST", multiple "do not" clauses) cause the model to return an empty response (content filter, not an error). The existing prompt works; don't embellish it.
- Adds `from typing import Union` and a `Number = Union[int, float]` type alias unsolicited. This can cause issues if validation checks for exact imports.
- **Large files (> ~80 lines):** confirmed truncation pattern from earlier session on Markdown docs. Do not use for large files.

**Observed output style:** `Union` type alias, adds imports, good docstring prose.

**Use for:** `docstrings`, `rename` on small code files (< 80 lines). Good fallback when Gemini is slow.  
**Avoid:** Files > 80 lines. Doc/Markdown tasks. Tasks where adding a `typing` import breaks something.

---

### `cloudflare` — Cloudflare Workers AI (API)
**Status:** Enabled, verified working  
**Quota:** Unlimited  
**Needs:** `CLOUDFLARE_API_KEY` + `CLOUDFLARE_ACCOUNT_ID` in `.env`

**Strengths:**
- Unlimited quota
- Reliable — no failures observed
- Complete output

**Weaknesses:**
- Less precise type annotations: uses `int` where `float` would be more correct (e.g. `clamp(value: int, lo: int, hi: int)`)
- Args omit type information from the description (just name, no type hint in doc)
- More terse Returns descriptions

**Observed output style:** `int` types (conservative), triple-quoted with `"""` on its own line, sparse Returns.

**Use for:** Fallback when Gemini unavailable. Good for `rename` where type precision doesn't matter.  
**Avoid:** Tasks where type accuracy matters (prefer Gemini or Kiro instead).

---

### `github_copilot_cli` — GitHub Copilot CLI
**Status:** Enabled, verified working  
**Quota:** 4/day (very limited — credit meter in GitHub settings)  
**Needs:** `COPILOT_GITHUB_TOKEN` in `.env`, `copilot` binary installed

**Strengths:**
- Produces valid, working output

**Weaknesses:**
- **4 requests per day** — treat as a last resort
- Adds `from typing import TypeVar` and `T = TypeVar("T", int, float)` unsolicited (less harmful than Union alias but still unexpected)
- Returns descriptions are terse ("The formatted byte count" with no detail)

**Observed output style:** TypeVar T alias, terse descriptions, adds imports.

**Use for:** Absolute last resort when all other providers are down or at quota.  
**Avoid:** Anything that can wait for another provider.

---

### `local_ollama` — Local Ollama (API)
**Status:** Enabled; timed out in all recent tests (60s limit, GPU likely busy)  
**Quota:** Unlimited  
**Needs:** Ollama running, `llama3.1:8b` pulled, GPU lock at `~/.cache/llm-gpu.lock`  
**Model:** `llama3.1:8b`

**Strengths:**
- Only provider that handles P0/P1 sensitive tasks
- Fully local — no data leaves the machine

**Weaknesses:**
- Slow: 60s timeout regularly exceeded
- Shares GPU with Librarian indexer — take lock first
- Quality of `llama3.1:8b` on code tasks unknown (always times out before completion)

**Use for:** P0/P1 tasks where data must not leave the machine. Only option for sensitive code.  
**Avoid:** Anything time-sensitive. Don't use when Librarian is indexing.

---

## File Size Limits

| File size | Recommendation |
|---|---|
| ≤ 60 lines | Safe for all providers |
| 61–100 lines | Use Gemini or Kiro; monitor diff for unexpected deletions |
| > 100 lines | Do the task yourself — truncation risk confirmed (Groq) |

The runner logs a warning at > 100 lines. A diff that removes large sections is truncation, not a logic change — discard with reason `"truncated — file too long"`.

---

## Task Type Notes

| Task | Notes |
|---|---|
| `docstrings` | ★ Best task type. All providers pass. Gemini and Kiro highest quality. |
| `rename` | Should work well — simpler than docstrings. Not yet empirically tested. |
| `tests_draft` | Output is a *new* test file, not a modification. Set `files` to the target test file path, not the source. Needs care. |
| `summarise` | Not yet tested. No code block needed — different output format. |
| `alternatives` | Not yet tested. Returns numbered list, no code block. |

---

## Known Issues

| Provider | Issue | Status |
|---|---|---|
| `grok_cli` | One `py_compile` validation failure on first run (second run clean) | Monitor — possibly intermittent |
| `groq` | Returns empty on over-instrumented prompts ("MUST", extra caps) | Avoid changing system prompt |
| `local_ollama` | Times out consistently (GPU busy / too slow) | Use only when Librarian is idle |
| `codex` | Requires paid OPENAI_API_KEY | Disabled |
| `kiro_cli` | Trains on data by default | Opt out in Settings before using |
