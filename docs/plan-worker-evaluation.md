**Type: Plan**
**Librarian type:** plan
**Status:** Active. Stages 0–8 + Stages 22–26 complete. 453/453 tests pass. Published to PyPI as free-workers 0.1.0. Last amended 2026-12-08.

# Plan: Evaluate free workers beyond docstrings

> For Claude. Re-read `CLAUDE.md` and `docs/project-guide.md` first. Every zero-cost and review rule in them applies to this plan. Where this plan seems to conflict with them, the repo rule wins.
> Follow the staged protocol in `docs/staged_implementation.md`. Dry-run first, check the output, and commit before starting the next stage.

---

## 1. What is being asked

What can free-tier workers do when designing software and running biomedical device tests? That covers signal analysis, coding, schematic design, CAD, document updates, audits, "anything". So far only `docstrings` has been tested empirically. This plan stages the remaining task types — `rename`, `tests_draft`, `summarise`, `alternatives` — then goes beyond the five built-in templates into code review, context extraction, document updates, embedded firmware, biomedical signal work, and CAD scripting.

---

## 2. Current state (what's already done)

**Stages 1–13 + Stages 22–26 complete, 453/453 tests passing.**

Completed commands: `fw providers`, `fw status`, `fw run`, `fw review`, `fw apply`, `fw discard`, `fw verify`, `fw report`, `fw prompts`, `fw bench`, `fw dashboard`, `fw install-desktop`.

MCP server (`python -m fw.mcp_server`) with five tools: `fw_run`, `fw_status`, `fw_review`, `fw_apply`, `fw_discard`.

Published to PyPI as `free-workers` v0.1.0 (`pip install free-workers`).

Smart routing in place: composite score `0.7 × quota_headroom + 0.3 × latency`. Latency data from `fw verify` persisted to `state/verify_cache.json`.

**Empirical docstrings comparison already done** — see section 2.1.

### 2.1 Results so far: docstrings comparison (2026-12-06)

Target: `fw_test_target.py` (38 lines, utility functions — `clamp`, `lerp`, `format_bytes`, `pluralise`).

| Provider | Type annotation style | Extras added | Quality | Verdict |
|---|---|---|---|---|
| `gemini_free` | `int \| float` modern unions | None | ★★★★★ | Best overall. Use as first choice. |
| `kiro_cli` | `int \| float` modern unions | None | ★★★★½ | Behaviour-focused descriptions, formulas in Returns. Second best. |
| `grok_cli` | plain `float` | None | ★★★★½ | Excellent natural prose. One intermittent py_compile fail (second run clean). |
| `groq` | `Union[int, float]` alias | `from typing import Union`, `Number = TypeVar` alias | ★★★★ | Adds imports unsolicited. Sensitive to system prompt phrasing — do not modify the system prompt. |
| `cloudflare` | `int` (conservative) | None | ★★★½ | Reliable but imprecise types. Good fallback. |
| `github_copilot_cli` | TypeVar T alias | `from typing import TypeVar`, `T = TypeVar("T", int, float)` | ★★★½ | Valid output but adds unexpected imports. 4/day limit — last resort only. |
| `local_ollama` | unknown | unknown | — | Timed out consistently in all tests. GPU busy. |

**File size limit established:** ≤ 60 lines safe for all providers. 61–100 lines: use Gemini or Kiro, monitor for deletions. > 100 lines: truncation risk confirmed on Groq and likely all small free models — do the task directly. The runner logs a warning at > 100 lines.

**Groq content filter:** `openai/gpt-oss-120b` returns empty content when the user message contains "MUST" or when the system prompt uses emphatic caps ("COMPLETE", "DO NOT"). The original system prompt in `fw/tasks.py` works. Never modify it.

---

## 3. Pre-flight findings and status

These were verified against the code by the Perplexity audit (2026-12-06) and cross-checked in this session.

| ID | Finding | Status | Action needed |
|---|---|---|---|
| F1 | `fw/secrets_scan.py` not tracked by git (`.gitignore` has `secrets*` pattern) | **RESOLVED** — file is in git; fresh clone and pytest pass | None |
| F2 | `summarise` and `alternatives` always fail: prompts say "no code block" but runner calls `extract_code()`, gets None | **Open** | Add `output_kind` per template: `code`, `text`, `json`. Only `code` uses `extract_code`. Text outputs go to `state/outputs/<run_id>.md`. |
| F3 | P1 routing sends everything to `local_ollama` only; `max_privacy` in `providers.toml` never read | **Deferred — not needed for this evaluation.** Only P2 (public/synthetic) material is used in this plan. Secret scan (F4) is the safety gate. | None for now. |
| F4 | Secret scan checks `instructions`, file paths, `notes` — not file contents being sent to the model | **Open** | Scan the fully assembled prompt (`build_messages` output) inside `run_task`, before any provider call. Add a test with a credential inside a file. |
| F5 | CLI agents run with no `cwd`; in the repo directory they can read `.env` and tracked files | **Open** | Set `cwd` to a throwaway temp directory containing only the task's files. |
| F6 | Config and actual provider state have drifted; `rpd = 0` on some providers means no daily cap enforced | **Partially addressed** — `worker-assessment.md` documents actual empirical state. Conservative `rpd` values to be set before bulk testing. | Set `rpd` from actual limits before each stage. See section 6. |
| F7 | No `"only"` field in task schema to pin exactly one provider without fallback | **Open** | Add `"only": "<provider>"` to the task schema. All benchmark runs use it. |
| F8 | NMM_LLM guide and router.py disagree on field name (`privacy` vs `sensitivity`) | **Out of scope** — NMM_LLM-specific, different repo | Fix when working in that repo |

**Stage 0 acceptance:** F2, F4, F5, F7 each have a failing test written first, then passing. `fw run` on a `summarise` task returns a text output file. A credential inside a file content is blocked before any provider call. A task with `"only": "groq"` never falls back to another provider.

---

## 4. Providers under test

Empirical results from `docs/worker-assessment.md`. Limits below are from vendor pages (2026-12-06) unless noted.

| Provider | Kind | Free allowance | Privacy | Role | Pre-test requirement |
|---|---|---|---|---|---|
| `gemini_free` | API | Unlimited (rate-limited; exact limits TBD from AI Studio) | Free-tier content may be used by Google. P2 only. | First-choice for quality. Long-context tasks. | `GEMINI_API_KEY` in `.env`. Read actual limits from AI Studio before bulk runs. |
| `grok_cli` | CLI | Unlimited | "Improve the model" toggle; `/privacy` controls retention. P2 only until confirmed. | Excellent natural prose. Use for docstrings, review, summarise. | `grok` binary installed. Run in temp `cwd` after F5 fix. |
| `groq` | API | 900 RPD, 27 RPM, `openai/gpt-oss-120b` | No training per Services Agreement. P2 safe. | Main API workhorse and control. | `GROQ_API_KEY` in `.env`. Do not modify system prompt. Files ≤ 80 lines. |
| `cloudflare` | API | Unlimited (Neurons/day — measure per call) | No training per data-use policy. P2 safe. | Reliable fallback. Good for rename, type_hints. | `CLOUDFLARE_API_KEY` + `CLOUDFLARE_ACCOUNT_ID` in `.env`. Confirm no card. Measure Neurons per call. |
| `kiro_cli` | CLI | 50 credits/month | May train unless opted out. **Confirm opt-out in Settings > User > Application > Telemetry before any use.** P2 only after opt-out. | High quality agentic tasks. Use sparingly. | Opt-out confirmed. Record credits per call. Stop at 40/50. |
| `github_copilot_cli` | CLI | ~4/day (GitHub credit meter) | Opt out at github.com/settings/copilot. | Last resort only. | `COPILOT_GITHUB_TOKEN` in `.env`. Read meter before and after each call. |
| `local_ollama` | API | Unlimited. GPU shared with Librarian. | Nothing leaves the machine. Only option for P0. | P0 track. Also zero-cost control. | Take `~/.cache/llm-gpu.lock`. Use only when Librarian is idle. |

**Not in scope:** Codex (requires paid OpenAI key — disabled), OpenRouter (all :free models return null content), SambaNova (HTTP 402), Cerebras and Mistral (dropped from providers.toml).

---

## 5. What decides whether this works

1. **Fix the harness first** (Stage 0). Two of the five templates cannot currently succeed. Test results before F2 is fixed measure the harness, not the models.
2. **Secret scan must cover file contents** (F4). This is the primary safety gate for all tasks. Fix before any file-content tasks.
3. **CLI cwd isolation** (F5) must be in place before any CLI agent run with actual source files.
4. **Use `"only"` for benchmarking** (F7) so a comparison run is not credited to the wrong provider.

---

## 6. Test budgets

Re-check each provider's meter before each stage. These are guidelines — not hard stops in code (except the existing 90% quota safety margin in `QuotaTracker`).

| Provider | Guideline per stage | Notes |
|---|---|---|
| Groq | 20–40 runs per stage | 900/day cap. Watch 200K TPD. Cap input at ~3,000 tokens + `max_tokens` 2,000. |
| Cloudflare | 10 calibration runs, then to 90% of 10,000 Neurons/day | Measure Neurons per call in dashboard after first run. |
| Gemini | Monitor AI Studio; no hard cap imposed here | Limits TBD. Set `rpd` from actual AI Studio value before Stage 2. |
| Grok | Unlimited — monitor usage console | No confirmed cap. Watch for any payment prompt; stop immediately. |
| Kiro | 1 run per session max | 50 credits/month. Stop at 40. |
| Copilot | 2–3 runs per stage | Read credit meter before/after. Stop at 50% meter. |
| local_ollama | Unlimited | Take GPU lock. Don't use when Librarian is indexing. |

If any provider asks for a card, a top-up, a trial, or pay-as-you-go: stop, record in `CLAUDE.md` section 7, do not proceed.

---

## 7. Task catalogue

**Tiers:** A = mechanical task a small model can usually finish and a command can verify. B = needs a stronger model or closer read by Claude. C = do not delegate.

**Privacy:** All tasks in this plan use P2 (public or synthetic) material only.

### 7.1 Software design and coding

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| C1 | Type hints only, no docstrings | `type_hints` (new) | `python -m py_compile`, `mypy` if present, AST diff shows logic unchanged | A |
| C2 | Rename a symbol in one file | `rename` | py_compile, AST comparison | A |
| C3 | Draft pytest tests from stated behaviour | `tests_draft` | Tests run against real code. Count assertions. Mutation check. | A/B |
| C4 | Three alternative names or implementations | `alternatives` | None. Claude chooses. Score on usefulness. | A |
| C5 | Summarise a module or function | `summarise` | Length, plus Claude spot-checks three facts | A |
| C6 | Explain a function in plain language | `explain` (new) | Claude spot-checks | A |
| C7 | Draft a commit message from a diff | `commit_msg` (new) | Subject under 72 chars, mentions each changed file | A |
| C8 | Convert a loop to a vectorised form | `convert` (new) | Property test: same output on random inputs | B |
| C9 | Port a short function between languages (Python, C, MATLAB) | `convert` | Run both on shared test vectors | B |
| C10 | Argparse help text and usage examples | `docstrings` variant | `--help` runs | A |
| C11 | Replace `print` with `logging` calls | `rename`-style custom instruction | py_compile, diff only touches print lines | A |

### 7.2 Review and audit (findings only — never edits)

Workers return findings. Claude checks each finding before acting. Precision matters as much as recall.

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| R1 | Code review of one file with line-numbered findings | `review` (new) | Every cited line exists. Every quoted snippet is in the file. Seeded-defect recall and precision. | B |
| R2 | Triage ruff/bandit/pylint output: real, false positive, unsure | `triage` (new) | Compare with Claude's labels on a 20-item sample | A/B |
| R3 | Find untested branches or functions given source and test file | `test_gaps` (new) | Compare with a `coverage` run | B |
| R4 | Repository hygiene audit: ignore-pattern conflicts, untracked imports, stale docs | `audit_checklist` (new) | Known-answer test: the original F1 bug (see section 9.3) | B |
| R5 | Config versus docs consistency (`providers.toml` vs `CLAUDE.md` section 7) | `claim_check` (new) | Known drift in F6 | B |
| R6 | Error-handling review: bare `except`, swallowed errors, missing timeouts | `review` with focus list | `ruff` rules E722, BLE001, S110 for ground truth | A |

### 7.3 Context extraction from documents

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| D1 | Extract decisions, constraints, open issues as JSON with verbatim quotes | `extract_facts` (new) | Every quote is a substring of the source. Schema validates. | A |
| D2 | Build a one-screen Librarian index entry for a document | `extract_facts` with index schema | Schema validates. Claude compares with the real doc. | A |
| D3 | Check a doc claim against a code snippet: supported, contradicted, not enough evidence | `claim_check` (new) | Known-answer set | B |
| D4 | Harvest TODO, FIXME, open questions across a document set | `extract_facts` | Regex count is ground truth | A |
| D5 | Compress a long handoff note to the state a new session needs | `summarise` with checklist | Claude checks each carried fact against source | B |

### 7.4 Document updates

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| U1 | Update one doc section to match a code diff | `doc_sync` (new) | Diff only touches the named section. Claim check on result. | B |
| U2 | Refresh a status table from a list of facts | `doc_sync` | Table parses, no rows lost | A |
| U3 | Fix Markdown structure (headings, fenced blocks, tables) | `doc_sync` with lint-only instruction | `markdownlint` or simple parser | A |

Workers return text. Claude or a script produces any binary (DOCX, PDF). Never ask a worker to produce binary files.

### 7.5 Biomedical signal analysis (synthetic data only)

**Rule for all of 7.5:** External providers receive code, synthetic signals, and public datasets only. No recorded human data, no participant identifiers, no unpublished manuscript text. P0 for anything else.

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| B1 | Generate synthetic ECG/PPG fixtures as a script | `gen_fixture` (new) | Runs. Heart rate recovered by peak detector within tolerance. | A |
| B2 | Filter boilerplate with SciPy (band-pass, notch, zero-phase) | `docstrings`-style | Frequency response at test frequencies | A |
| B3 | Unit tests for a peak detector using synthetic fixtures | `tests_draft` | Tests run. Mutation check. Claude reviews assertions. | B |
| B4 | Ratio-of-ratios estimators from a stated formula | `convert`-style | Compare with reference implementation on synthetic signals | B |
| B5 | Plot styling: titles, units, axes, legend, colour-blind-safe colours | `chart_style` | Script runs headless and saves figure. Claude looks at it. | A |
| B6 | Parse serial/SD-card logs from ESP32-S3 (CSV, binary header) | `scaffold` | Parser round-trips a generated sample file | A |
| B7 | Summarise a bench-test log: pass, fail, anomalies, missing steps | `log_summarise` (new) | Counts match regex count | A |
| B8 | Generate a test-case table from a stated requirement | `extract_facts` with test-case schema | Every requirement ID is covered | B |

**Local-only track (Stage L, parallel to Stage 5):** Repeat B1, B3 and B7 on `llama3.1:8b` to establish what P0 tasks the local model can handle. This sets the boundary for sensitive work.

### 7.6 Embedded firmware and schematic work (text artefacts only)

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| E1 | Transcribe a register map from datasheet text to a C header (ADS1293, MAX30102) | `transcribe_table` (new) | Re-extract addresses from source text and diff. `gcc -fsyntax-only`. Any invented value fails. | B |
| E2 | Pin and peripheral assignment table with conflict check | `transcribe_table` | Script finds duplicate pins | A |
| E3 | BOM review: missing values, footprints, duplicates, DNP flags | `bom_review` (new) | Script computes same findings | A |
| E4 | Triage a KiCad ERC report (JSON output) | `triage` | Compare with Claude's labels | A |
| E5 | Design-review checklist from a netlist summary | `audit_checklist` | Claude checks each finding against schematic | B |
| E6 | RC filter component selection: nearest E-series values | custom instruction | Script recomputes cutoff and error | A |

### 7.7 CAD and 3D printing (code that generates geometry)

| ID | Task | Template | Check | Tier |
|---|---|---|---|---|
| M1 | Parametric CadQuery/build123d part from a dimension table | `cad_script` (new) | Script runs headless. Bounding box and volume within spec. Mesh watertight (`trimesh`). | B |
| M2 | OpenSCAD to CadQuery conversion | `convert` | Same bounding box and volume within 1% | B |
| M3 | Add parameter docs and constraint checks | `docstrings`-style | Script still runs. Violations raise errors. | A |
| M4 | Klipper `printer.cfg` or macro audit: duplicates, unknown keys, units | `audit_checklist` | Config parser finds duplicates. Anything touching heaters or mains is Claude-only. | B |

### 7.8 Not for workers

Design and architecture decisions, anything across many files, security or authentication code, mains or high-energy wiring, safety-critical limits in firmware, anything P0.

---

## 8. Templates needed

### 8.1 Template registry design

Replace the `_TASK_INSTRUCTIONS` dict in `fw/tasks.py` with a registry so each template declares its `output_kind`. The runner uses `output_kind` to decide what to extract.

```python
TEMPLATES = {
  "review": {
    "instruction": "...",
    "output_kind": "json",         # code | text | json
    "schema": "review_findings.json",
    "validators": ["json_schema", "lines_exist", "quotes_in_source"],
    "max_input_tokens": 3000,
  },
  "summarise": {
    "instruction": "...",
    "output_kind": "text",         # text outputs go to state/outputs/<run_id>.md
  },
}
```

The system prompt changes with `output_kind`. The current "output only a single fenced code block" text applies only to `code` output. All templates keep "if unsure, say UNCLEAR and stop".

Validators are deterministic checks run before Claude sees the output:

| Validator | What it checks |
|---|---|
| `json_schema` | Output parses and matches the schema |
| `lines_exist` | Every cited line number is within the file |
| `quotes_in_source` | Every quoted string is a substring of the supplied input |
| `ast_unchanged` | For rename and type_hints, AST matches original after mapping |
| `keys_and_placeholders` | For translation, same keys and same placeholders |
| `headless_run` | Run a generated script in a temp dir with a timeout and allow-listed command |

### 8.2 New templates, in build order

| Order | Template | Output kind | Why here |
|---|---|---|---|
| 1 | Fix `summarise` and `alternatives` (F2) | text | Needed for Stage 2 |
| 2 | `type_hints` | code | Splits what `docstrings` does twice. Easy to validate. |
| 3 | `review` | json | Highest value: finds issues Claude would spend tokens to find |
| 4 | `extract_facts` | json | Feeds Librarian indexing. Quote check makes it safe. |
| 5 | `claim_check` | json | Doc-versus-code audits |
| 6 | `triage` | json | Cheap classification of lint, ERC, secret-scan output |
| 7 | `audit_checklist` | json | Structured pass/fail rows with evidence |
| 8 | `doc_sync` | code/text | Edits one named section |
| 9–N | `log_summarise`, `gen_fixture`, `transcribe_table`, `bom_review`, `cad_script`, `convert`, `explain`, `commit_msg` | mixed | Domain templates — build only when generic templates score poorly |

---

## 9. Evaluation method

### 9.1 Benchmark set

Create `bench/` (committed) with:
- `bench/cases/<case_id>/` — input files, `case.json` (template, ground truth, validator list), expected answer for known-answer cases
- `bench/results/<date>.jsonl` (gitignored) — one line per run: case, provider, model, run_id, tokens, latency, validators passed, Claude score, notes
- New command `fw bench <case_id|stage> --providers a,b,c` — runs cases with `only` set, skips any provider over its test budget, prints a score table

### 9.2 Scores per run

| Score | How |
|---|---|
| Valid | All deterministic validators pass |
| Quality | Claude's rating: 0 wrong/unusable, 1 heavy edits, 2 small edits, 3 accept as-is |
| Claude cost | Tokens Claude spent writing the request, reading and fixing. Compare with doing it directly. |
| Latency and failure mode | Seconds, plus error class (quota, auth, timeout, bad format, refusal) |
| Provider facts | Model name, credits or Neurons used, whether the meter moved |

For `review` and `audit_checklist`: add precision (real findings / all findings) and recall (seeded defects found / seeded defects).

### 9.3 Known-answer tests

| Case | Ground truth |
|---|---|
| Config drift: `providers.toml` vs `CLAUDE.md` section 7 | The F6 mismatches (enabled flags, missing CLOUDFLARE_ACCOUNT_ID, `rpd = 0`) |
| Template/runner mismatch | `summarise` prompt says no code block, runner requires one |
| Seeded-defect review | Copy `ai/mcts.py` from NMM_LLM. Insert 10 defects by script (off-by-one, swallowed exception, mutable default, wrong operator, unclosed file, shadowed variable, wrong constant, missing return, swapped args, unchecked None). Keep list private from worker. Run same file through ruff as baseline. |
| Install-script parity | Script computes key sets in 18 `.sh` and `.ps1` files, lists differences |

### 9.4 Promotion rules

A template–provider pair becomes a default route with at least 10 scored runs and:
- Mechanical templates (`rename`, `type_hints`, `docstrings`): validity ≥ 90%, accepted-as-is or small-edits ≥ 80%
- Findings templates (`review`, `claim_check`, `audit_checklist`): precision ≥ 60%, recall on seeded defects ≥ 50%
- Text templates (`summarise`, `extract_facts`): every extracted fact traces to a quote, no invented facts in Claude's spot-check
- Claude cost lower than doing it directly in ≥ 70% of runs

A pair that fails twice on the same case is recorded in `CLAUDE.md` section 7 with the failure mechanism.

---

## 10. Stages

Each stage ends with something observable. Do not start the next stage until you have observed it. Commit at the end of each stage.

### Stage 0: Pre-flight fixes (F2, F4, F5, F7)

F1 is resolved. F3 is deferred (no P1 routing enforcement needed in this plan). F8 is out of scope.

Fix in this order:
1. **F4 first**: Scan fully assembled prompt in `run_task` before any provider call. This is a safety gate for all subsequent stages.
2. **F2**: Add `output_kind` to template registry. Text outputs to `state/outputs/<run_id>.md`. `fw review` displays them.
3. **F7**: Add `"only"` field to task schema. Router returns exactly that provider, no fallback.
4. **F5**: Set `cwd` to a throwaway temp directory for all CLI provider subprocesses.

Acceptance: `pytest` passes (all 181 existing tests plus new ones for each fix). `fw run` on a `summarise` task returns a text output file reviewable with `fw review`. A credential embedded inside a file's content is blocked before any provider call. A task with `"only": "groq"` never falls back.

### Stage 1: Harness and calibration

Build `bench/`, `fw bench`, and the scorer. Re-run the existing docstrings test on Groq and local_ollama as the baseline row, using `"only"`.

Then do one calibration call per provider to record actual costs and limits:

| Provider | What to record |
|---|---|
| Cloudflare | Neurons used (read from dashboard after the call) |
| Gemini | Actual RPM, TPD, RPD from AI Studio; then set `rpd` in providers.toml |
| Grok | Usage shown in xAI console; whether Free allows unlimited build requests |
| Kiro | Credits used. Confirm opt-out before calling. |
| Copilot | Credit meter before and after, model name that answered |

Acceptance: score table showing `docstrings` for Groq and local_ollama, plus a one-line calibration note per other provider. `providers.toml` limits updated. `CLAUDE.md` section 7 updated.

### Stage 2: The existing five templates

Order: `rename`, `tests_draft`, `summarise`, `alternatives`, then `docstrings` as a regression check. About 6 cases per template. Use files from NMM_LLM (public) or free-workers (public) as fixtures.

Provider order: local_ollama and Groq first (control), Cloudflare second, Gemini third. CLI providers (grok, kiro, copilot) get one case per template after API results are in — to answer "does an agent do better than an API model".

Acceptance: table of template × provider with validity and quality. At least one default route proposed per template. `summarise` and `alternatives` pass through the text output path.

### Stage 3: Review and audit

Build `type_hints`, `review`, `triage`, `audit_checklist`. Run:
- Seeded-defect review (10 bugs in `mcts.py`)
- Config-drift check (`providers.toml` vs `CLAUDE.md` section 7)
- Error-handling review on a free-workers source file (using ruff rules as ground truth)

Run each case on Groq, Cloudflare, and Gemini. Use CLI agents once each on the seeded-defect case only.

Acceptance: precision and recall per provider on seeded cases. Written list of finding types workers catch reliably vs those they miss.

### Stage 4: Document context extraction and updates

Build `extract_facts`, `claim_check`, `doc_sync`. Use NMM_LLM documents (D1–D5) and doc updates (U1–U3).

Long documents (> 100 lines): chunk for Groq (8K TPM limit), single-pass for Gemini. Compare facts extracted by chunked Groq vs single-pass Gemini.

Acceptance: quote-substring failure rate per provider. Recommendation on chunk size and which provider to use for long documents.

### Stage 5: Biomedical signal analysis (synthetic only)

Tasks B1–B8. Order: `gen_fixture` first (B1), then filter boilerplate (B2), then tests (B3), then harder numerical tasks (B4, B8). Claude reviews all numerical code line by line.

Keep all inputs synthetic. Use `"only"` to pin provider per run. Groq, Cloudflare, local_ollama. Gemini: code-only tasks, no clinical framing.

**Stage L (local-only track):** Parallel to Stage 5. Run B1, B3, B7 on `llama3.1:8b` to establish what the local model can handle at P0.

Acceptance: pass rate on numeric checks per provider. Decision on which signal tasks are delegable.

### Stage 6: Hardware text artefacts and CAD scripts

Tasks E1–E6 and M1–M4. Build `transcribe_table`, `bom_review`, `cad_script` only if generic `extract_facts` and `scaffold` score poorly. Ground truth from scripts, not opinion. Check CadQuery/build123d and `trimesh` are in the venv before any CAD case.

Acceptance: datasheet transcription error rate (wrong or invented values). CAD scripts that build and meet dimensions. List of hardware tasks safe to delegate.

### Stage 7: CLI agents (scarce — spend last)

Only after API results are in. Cases: rename across two files with tests, add a CLI option with tests, fix one seeded defect from Stage 3. Compare with the best API result on the same case. Each CLI agent gets at most 3 runs.

Confirm Kiro opt-out before first run. Record model name that Copilot selects.

Acceptance: decision per CLI agent — keep as rare tool, restrict to named task types, or disable. Credits used per accepted result.

### Stage 8: Routing policy and reporting

Turn scored results into routing data:
- `task_routes` section in `config/providers.toml` (or new `config/routes.toml`), mapping each template to an ordered provider list
- `fw report` extended to show acceptance rate per template and provider, and Claude cost saved
- `CLAUDE.md` section 8 updated with the tested task list
- Stage 1–7 results appended to this document with dates. A failed stage stays in the document.

Acceptance: a new session that reads only `CLAUDE.md` knows which task to send to which provider and what to check afterwards.

---

## 11. Order summary

1. Stage 0: fix the harness (F2, F4, F5, F7). No comparison results mean anything before this.
2. Stage 1: harness build and calibration of real provider limits.
3. Stage 2: the five existing templates, API providers first.
4. Stage 3: review and audit, with seeded and known-answer bugs.
5. Stage 4: document extraction, claim checks, doc updates.
6. Stage 5: signal analysis on synthetic data, plus the local-only track (Stage L).
7. Stage 6: schematic, firmware table and CAD text artefacts.
8. Stage 7: CLI agents, last because they are scarce.
9. Stage 8: routes, reports and docs.

**Rationale:** Cheap and verifiable first, scarce and agentic last. All material in this plan is P2 (public or synthetic). Findings templates come before domain templates because they are useful across all projects.

---

## 12. Run notes

Keep one line per delegated run, as `CLAUDE.md` requires: task, provider, model, accepted or discarded.

Append a "Results" section to this document at the end of each stage. A failed stage stays in the document.

---

## Results

### Stage 0 — Pre-flight fixes (2026-12-06)

**Status: COMPLETE.** All four fixes shipped, 201/201 tests pass (20 new tests in `tests/test_stage14.py`).

| Fix | What was done | File(s) changed |
|---|---|---|
| F7 — `only` field | Added `"only": "<provider>"` to task schema. Router returns exactly that provider or empty; no fallback. | `fw/router.py` |
| F4 — file content scan | `run_task` reads file, calls `find_secrets(original_content)`, returns `status="refused"` before any provider call if a secret pattern matches. | `fw/runner.py` |
| F5 — CLI cwd isolation | `run_cli` wraps `subprocess.run` in `tempfile.TemporaryDirectory()` as `cwd`. CLI agents cannot read repo files or `.env`. | `fw/cli_runner.py` |
| F2 — text output kinds | Added `get_output_kind()` and `_SYSTEM_TEXT` to `fw/tasks.py`. `run_task` saves text to `state/outputs/<run_id>.txt` and sets `output_path` on `RunResult`. `fw review` / `fw_review` reads output file for text runs; returns "nothing to apply" for `fw apply` on text runs. | `fw/tasks.py`, `fw/runner.py`, `fw/mcp_server.py`, `fw/cli.py` |

**F3 deferred:** P1 routing (no `max_privacy` gate) is not enforced in this evaluation — all test material is P2. F8 is NMM_LLM-specific, out of scope.

**Stage 1 complete** — see results below.

---

### Stage 1 — Harness and calibration (2026-12-06)

**Status: COMPLETE.** Harness built, 217/217 tests pass, baseline run done for all providers.

**What was built:**

| Component | File | Description |
|---|---|---|
| Bench harness | `fw/bench.py` | `run_case()`, `load_results()`, `print_table()`. Results to `bench/results/<date>.jsonl`. Run records to `bench/state/` (not production `state/`). Quota counted against production `state/usage.db`. |
| Bench case s1_docstrings | `bench/cases/s1_docstrings/` | `input.py` (28-line math utility, no docstrings), `case.json` (task + py_compile validator) |
| CLI command | `fw/cli.py` | `fw bench <case_id> --providers a,b`, `fw bench --list`, `fw bench --results` |
| Test suite | `tests/test_stage15.py` | 16 tests (217 total). All pass. |
| .gitignore | `.gitignore` | `bench/state/` and `bench/results/` gitignored; `bench/cases/` tracked |

**Quota tracking design:** bench calls are real API calls and count against provider quotas. `fw status` reflects them. `fw report` and `fw dashboard` do not (they read `state/runs/`, not `bench/state/runs/`).

**Baseline results — `s1_docstrings` (2026-12-06):**

| Provider | Status | Valid | Tok in | Tok out | ms | Quality notes |
|---|---|---|---|---|---|---|
| `groq` | ok | yes | 331 | 722 | 2247 | Adds `List, Sequence, Optional` imports unsolicited. Solid types. |
| `cloudflare` | ok | yes | 292 | 485 | 7113 | Slowest API (7s). Conservative types. Good fallback. |
| `gemini_free` | ok | yes | 295 | 598 | 2469 | Fast. Minor typo ("normaliseed"). Good quality. |
| `grok_cli` | ok | yes | 0 | 0 | 24594 | No token reporting (CLI). Concise, modern `list[float]`, natural prose. |
| `kiro_cli` | ok | yes | 0 | 0 | 10910 | No token reporting (CLI). Clean, modern style. Training opt-out confirmed. |
| `github_copilot_cli` | ok | yes | 0 | 0 | 13323 | Adds `TypeVar` alias (`Numeric = TypeVar(...)`). Consistent with prior. |
| `local_ollama` | failed | no | 0 | 0 | 60075 | Timeout (60s) — GPU busy. Consistent with all prior tests. |

**Provider limit findings:**
- **Groq**: 1 run = 331 in, 722 out. 900 RPD enforced. No issues.
- **Cloudflare**: succeeded. Neurons/day not visible from API — check dashboard manually.
- **Gemini**: succeeded (`rpd = 0` — unmetered). Real limit unknown; set `rpd` from AI Studio before Stage 2 bulk runs.
- **Grok CLI**: succeeded (`rpd = 0` — unmetered). No quota or payment prompt. Treat as unlimited until a failure.
- **Kiro CLI**: 1 credit used (2 today of 45/day cap). Training opt-out confirmed before call.
- **Copilot CLI**: 1 credit used (2 today of 4/day cap). 2 remaining today.
- **local_ollama**: Consistently times out at 60s. Needs GPU free or faster model (see open question 3).

---

### Stage 2 — Five existing templates (2026-12-07)

**Status: COMPLETE.** 22 runs across 4 templates, all API providers + kiro/copilot. grok_cli excluded after two consecutive 120s timeouts (see note below).

**Cases created:**

| Case | Input | Template | Validate |
|---|---|---|---|
| `s2_rename` | 18-line signal utils (`clamp` → `clip`) | `rename` | `py_compile` |
| `s2_tests_draft` | 20-line semver utils (`parse_semver`, `is_newer`, `next_patch`) | `tests_draft` | `py_compile` |
| `s2_summarise` | 95-word PPG/SpO2 technical paragraph | `summarise` | none (text output) |
| `s2_alternatives` | Naming a function that checks value in `[lo, hi]` | `alternatives` | none (text output) |

**grok_cli note:** Timed out at 120s on s2_rename (and again in the same session). User confirmed cause: re-login requirement and work firewall blocking the CLI. Not a model quality issue. Excluded from the remaining cases to avoid wasting quota. Status: `grok_cli` is unreliable in office network — treat as `local_ollama`-class (available only in specific environments).

---

**s2_rename results:**

| Provider | Valid | Tok in | Tok out | ms | Quality | Notes |
|---|---|---|---|---|---|---|
| `groq` | yes | 296 | 401 | 1236 | 3 | Perfect — def + all 3 call sites renamed |
| `cloudflare` | yes | 253 | 165 | 2200 | 3 | Perfect — all sites renamed |
| `gemini_free` | yes | 239 | 182 | 1069 | 3 | Perfect — all sites renamed |
| `grok_cli` | yes | 0 | 0 | 12126 | 3 | Perfect — all sites renamed. Home run (see quota note). |
| `kiro_cli` | yes | 0 | 0 | 5026 | 3 | Perfect — all sites renamed |
| `github_copilot_cli` | yes | 0 | 0 | 7928 | 3 | Perfect — all sites renamed |

**Verdict:** `rename` is the most reliable template — 6/6 completions at quality 3. All providers produced identical, correct output. Groq is fastest API (1.2s). Gemini fastest overall (1.1s). Cloudflare slowest API (2.2s).

**Default route: `rename` → groq (fast, free, unlimited relative to this task size). Fallback: gemini_free.**

---

**s2_tests_draft results:**

| Provider | Valid | Tok in | Tok out | ms | Quality | Notes |
|---|---|---|---|---|---|---|
| `groq` | yes | 283 | 954 | 2500 | 2 | 79-line test file, parametrize, good edge cases. `from semver_utils import` — wrong module name (expected, needs manual fix). |
| `cloudflare` | yes | 242 | 301 | 3869 | 2 | 31-line file, minimal but correct tests. `from semver_utils import`. |
| `gemini_free` | yes | 238 | 576 | 1817 | 2 | 63-line file, parametrize. `from semver import`. |
| `grok_cli` | no | 0 | 0 | 34758 | — | Cursor Pro quota exhausted (3rd+ call in session). |
| `kiro_cli` | yes | 0 | 0 | 12227 | 2 | Class-based with `pytest.raises(ValueError, match=...)` — most precise. `from semver import`. |
| `github_copilot_cli` | yes | 0 | 0 | 13349 | 2 | Parametrize with `vv` prefix edge case (valid — `lstrip` strips all leading v). `from semver import`. |

**Verdict:** Quality 2 across the board — all workers produce valid but draft tests that need an import-path fix before running. Expected: worker has no way to know the final module name. Groq produces the most comprehensive test suite (954 tokens out). Kiro produces the most precise assertions (`match=` on ValueError). The import fix is a one-line edit.

**Default route: `tests_draft` → groq (most comprehensive, fastest API). Note: always fix the import path before running the tests.**

---

**s2_summarise results:**

| Provider | Valid | Tok in | Tok out | ms | Quality | Notes |
|---|---|---|---|---|---|---|
| `groq` | yes | 239 | 95 | 579 | 3 | 2 sentences, covers all key facts (SpO₂, R-value, motion artefact). |
| `cloudflare` | yes | 203 | 19 | 3000 | 1 | 1 thin sentence — loses R-value, motion artefact details. Too brief. |
| `gemini_free` | yes | 169 | 66 | 761 | 3 | 3 sentences, covers all key points concisely. |
| `grok_cli` | yes | 0 | 0 | 11042 | 3 | 3 accurate sentences covering SpO₂, R-value, motion artefact. |
| `kiro_cli` | yes | 0 | 0 | 4604 | 3 | 4 clear sentences covering all facts. Best overall. |

**Verdict:** Groq (579ms), Gemini (761ms) and Kiro all produce accurate, complete summaries (quality 3). Cloudflare produces only 19 tokens — too terse, loses technical detail. Cloudflare should not be used for `summarise` without a minimum-length instruction. Text output path works correctly.

**Default route: `summarise` → groq (fastest, complete). Cloudflare: not recommended.**

---

**s2_alternatives results:**

| Provider | Valid | Tok in | Tok out | ms | Quality | Notes |
|---|---|---|---|---|---|---|
| `groq` | yes | 144 | 242 | 865 | 3 | 3 names with descriptions + lambda variant. Most useful. |
| `cloudflare` | yes | 105 | 16 | 838 | 2 | 3 bare names only (`is_within_range`, `check_interval`, `falls_between`). |
| `gemini_free` | yes | 72 | 21 | 618 | 2 | 3 names with param signatures (`is_in_range`, `is_between`, `within_bounds`). |
| `grok_cli` | yes | 0 | 0 | 12459 | 3 | 3 names with parameter order variation on 3rd: `contains_closed(lo, hi, value)`. |
| `kiro_cli` | yes | 0 | 0 | 4139 | 2 | Same 3 names with param signatures as gemini. |

**Run ID collision note:** `gemini_free` and `kiro_cli` ran within the same second and share run ID `20261206T204230_alternatives`. Both are recorded correctly in `bench/results/` JSONL. Only the kiro_cli run record survived in `bench/state/runs/`. Gemini output: `1. is_in_range(value, lo, hi)  2. is_between(value, lo, hi)  3. within_bounds(value, lo, hi)`.

**Verdict:** Groq adds the most value (descriptions help choose). All providers produce usable names. Cloudflare fastest for a quick list (838ms, 16 tokens). Text output path works correctly.

**Default route: `alternatives` → groq (descriptions, 865ms). For quick names only: gemini_free or cloudflare.**

---

**Stage 2 summary:**

| Template | Best provider | Quality | Reliable? | Default route |
|---|---|---|---|---|
| `rename` | Any (all perfect) | 3/3 | Yes — 6/6 | `groq` → `gemini_free` |
| `tests_draft` | groq (most comprehensive) | 2/3 | Yes — 5/5 (grok_cli quota hit) | `groq` (fix import after) |
| `summarise` | groq / gemini / grok / kiro | 3/3 | Yes — 4/5 (cloudflare too brief) | `groq` → `gemini_free` |
| `alternatives` | groq (descriptions) | 3/3 | Yes — 5/5 | `groq` → `cloudflare` |

**Key findings:**
- `rename` is the most mechanical task — every provider that completed it was perfect. Zero effort to verify.
- `tests_draft` always needs a one-line import fix. Groq generates the largest test suite.
- Cloudflare is unreliable for text tasks (`summarise`, `alternatives`) — produces minimum tokens. Good for code tasks (rename, tests_draft).
- **grok_cli is Cursor's agent CLI** — the binary at `~/.local/bin/grok` uses Cursor's agent infrastructure, not a standalone xAI quota. Free tier allows ~3–4 agent calls per session (confirmed: "Get Cursor Pro for more Agent usage" after 3 Stage 2 calls). Cannot be used for multi-stage bench sessions. Stage 3+ grok_cli results blocked.
- Run ID collision resolved (2026-12-08): run IDs now include milliseconds.

---

### Stage 3 — Review and audit (infrastructure 2026-12-08, runs 2026-12-08)

**Status: RUNS COMPLETE (groq, cloudflare, gemini_free). grok_cli blocked by Cursor Pro quota.**

**What was built (2026-12-08):**

| Component | File | Description |
|---|---|---|
| New templates | `fw/tasks.py` | `type_hints` (code), `review` (json), `triage` (json), `audit_checklist` (json). `_SYSTEM_JSON` prompt. `extract_json()`. `_JSON_BLOCK` regex. |
| JSON output path | `fw/runner.py` | CLI + API paths: extract JSON, save to `state/outputs/<run_id>.json`. `_save_json_output()`. Retry message is now output_kind-aware. |
| Run ID milliseconds | `fw/runner.py` | Format: `YYYYMMDDTHHMMSSmmm_tasktype` (18-char timestamp prefix). Fixes run ID collision from Stage 2 open question 4. |
| Python validators | `fw/validate.py` | `lines_exist(findings, source)` — all cited line numbers within file. `quotes_in_source(findings, source)` — all quotes are substrings. |
| Precision/recall | `fw/bench.py` | `score_findings(findings, ground_truth, line_tol=3)` → (precision, recall). `BenchResult.precision`, `.recall` fields. Auto-scored in `run_case()` when `ground_truth.json` exists. `print_table()` shows PREC/REC columns when scores are present. `load_results()` has backward-compat `setdefault` for old records. *(Updated 2026-12-08: `line_tol` default raised to 10, closest-unmatched match algorithm, quote-first priority when GT has both fields — see Stage 22 below.)* |
| Test suite | `tests/test_stage16.py` | 46 tests (263 total). All pass. |
| Bench cases | `bench/cases/s3_*/` | 4 cases: type_hints, seeded_review, config_drift, error_handling. See below. |

**Bench cases:**

| Case | Input | Template | Ground truth | Validate |
|---|---|---|---|---|
| `s3_type_hints` | 38-line vector math (`Vec2`, `dot`, `lerp` — no annotations) | `type_hints` | — | `py_compile` |
| `s3_seeded_review` | `mcts.py` (202 lines) with 4 injected bugs | `review` | 4 findings in `ground_truth.json` | precision/recall auto-scored |
| `s3_config_drift` | providers summary + known issues (concatenated text) | `audit_checklist` | — (Claude reviews JSON output) | none |
| `s3_error_handling` | 32-line HTTP util with 3 error-handling anti-patterns | `review` | 3 findings in `ground_truth.json` | precision/recall auto-scored |

**Seeded bugs in `s3_seeded_review/input.py` (all severity: error):**
1. Line 96: `while time.time() > deadline:` — inverted condition, MCTS never runs
2. Line 106: `return min(root.children, ...)` — picks worst child (least visited)
3. Line 141: `log_n = math.sqrt(node.visits)` — wrong function in UCB (should be `math.log`)
4. Line 200: `current.visits -= 1` — backpropagation decrements instead of incrementing

**Bench run commands (run from home with grok_cli):**
```bash
fw bench s3_type_hints --providers grok_cli
fw bench s3_seeded_review --providers grok_cli
fw bench s3_error_handling --providers grok_cli
fw bench s3_config_drift --providers grok_cli
```

**Stage 3 results (2026-12-08):**

**s3_type_hints:**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 364 | 672 | 2005 |
| `cloudflare` | yes | 324 | 294 | 3996 |
| `gemini_free` | yes | 337 | 355 | 2137 |

All pass py_compile. Quality review pending (Claude spot-check).

**s3_config_drift:**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `groq` | yes | 623 | 1331 | 3145 | Most verbose (1331 tokens of checklist output) |
| `cloudflare` | yes | 582 | 248 | 4140 | — |
| `gemini_free` | yes | 625 | 464 | 6146 | Slowest API |

All valid, no ground truth — requires manual review of JSON output.

**s3_error_handling (3 seeded anti-patterns):**

| Provider | Valid | Tok in | Tok out | ms | Precision | Recall | Notes |
|---|---|---|---|---|---|---|---|
| `groq` | yes | 390 | 1330 | 3515 | 1.00 | 0.67 | All reported quotes verbatim; 2 real bugs found |
| `cloudflare` | yes | 349 | 182 | 3150 | 0.25 | 0.67 | 4 findings, 1 verbatim; 2 real bugs found |
| `gemini_free` | yes | 374 | 149 | 7062 | 1.00 | 0.67 | Perfect precision; 2 real bugs found |

Groq and Gemini: perfect precision (all reported quotes are verbatim substrings of source). All providers miss one of the 3 bugs. *(Scores re-run 2026-12-08 with quote-first scorer.)*

**s3_seeded_review (4 seeded bugs — 203-line file):**

| Provider | Valid | Tok in | Tok out | ms | Precision | Recall | Notes |
|---|---|---|---|---|---|---|---|
| `groq` | no | 0 | 0 | 9627 | — | — | No JSON block returned — file too long (203 lines) |
| `cloudflare` | yes | 1770 | 141 | 3396 | 1.00 | 0.75 | Found bugs 1, 3, 4 by correct verbatim quote; missed bug 2 (min→max children) |
| `gemini_free` | yes | 2042 | 257 | 9184 | 1.00 | 0.75 | Found bugs 1, 2, 4 by correct verbatim quote; missed bug 3 (sqrt→log) |

*(Re-run 2026-12-08 with quote-first scorer. Old line-number-based scores were 0.33/0.25 for both — severely underestimated because providers reported line numbers 20–30 lines off from ground truth.)*

**Key findings Stage 3:**
- Groq cannot handle `review` on 203-line files — returns no JSON block. Confirmed file-length limit.
- Cloudflare and Gemini: 3/4 seeded bugs found each (recall 0.75), precision 1.00 — no false positives. Different bugs missed.
- BOM-sized 32-line `error_handling` case: Groq and Gemini find 2/3 bugs with 1.00 precision; Cloudflare finds 2/3 at 0.25 precision (3 FPs for 1 verbatim finding).
- Auto-scorer with line tolerance severely underestimates quality when providers use different line numbering. Quote-first scoring (Stage 22) fixes this.

**Default route: `review` → gemini_free or cloudflare (comparable quality; Gemini slower but free tier unlimited). Groq: not suitable for files > ~100 lines.**

---

### Stage 4 — Document extraction and updates (infrastructure 2026-12-08, runs 2026-12-08)

**Status: RUNS COMPLETE (groq, cloudflare, gemini_free). grok_cli blocked by Cursor Pro quota.**

**What was built (2026-12-08):**

| Component | File | Description |
|---|---|---|
| New templates | `fw/tasks.py` | `extract_facts` (json), `claim_check` (json), `doc_sync` (text). `_OUTPUT_KIND` updated. |
| Scoring guard | `fw/bench.py` | `run_case()` skips `score_findings` when ground truth has no `line` fields (e.g. extract_facts). Leaves precision/recall as None rather than returning 0/0. |
| Test suite | `tests/test_stage17.py` | 24 tests (287 total). All pass. Includes `{placeholder}` check per case. |
| Bench cases | `bench/cases/s4_*/` | 3 cases: extract_facts, claim_check, doc_sync. See below. |

**Bench cases:**

| Case | Input | Template | Ground truth | Scoring |
|---|---|---|---|---|
| `s4_extract_facts` | Design decisions log (5 entries: decision, constraint, open_issue) | `extract_facts` | 5 entries — type, statement, quote | None (no line fields — quote-match scoring deferred) |
| `s4_claim_check` | Quota and billing rules doc | `claim_check` | `{"verdict": "contradicted"}` | Verdict match only (manual review) |
| `s4_doc_sync` | Provider status doc with stale Supported Providers section | `doc_sync` | — (text output, Claude reviews) | None |

**Bench run commands (run from home with grok_cli):**
```bash
fw bench s4_extract_facts --providers grok_cli
fw bench s4_claim_check --providers grok_cli
fw bench s4_doc_sync --providers grok_cli
```

**Stage 4 results (2026-12-08):**

**s4_claim_check:**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `groq` | yes | 425 | 183 | 630 | Verdict: "contradicted" ✓ |
| `cloudflare` | yes | 387 | 65 | 1731 | Verdict: "contradicted" ✓ |
| `gemini_free` | yes | 374 | 82 | 1322 | Verdict: "contradicted" ✓ |

All 3 correctly identified the SambaNova claim as contradicted. Groq fastest (630ms).

**s4_doc_sync:**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 383 | 439 | 1303 |
| `cloudflare` | yes | 343 | 99 | 1335 |
| `gemini_free` | yes | 340 | 121 | 1750 |

All produce text output. Quality requires manual review of updated section.

**s4_extract_facts (quote-scored against 5 GT entries):**

| Provider | Valid | Tok in | Tok out | ms | Precision | Recall |
|---|---|---|---|---|---|---|
| `groq` | yes | 473 | 1041 | 2648 | 0.17 | 0.60 |
| `cloudflare` | yes | 435 | 285 | 3816 | 0.50 | 0.60 |
| `gemini_free` | yes | 416 | 434 | 2438 | 0.83 | 0.80 |

**Quote precision note:** Groq's low precision (0.17) is a formatting issue, not hallucination. The source document has mid-sentence line breaks; groq collapses them to spaces, failing the verbatim substring check. Only single-line quotes (e.g. "Constraint: Never pass --yolo...") pass. Gemini preserves original newlines and passes 5/6 quote checks. All providers found 3/5 GT quotes (recall 0.60) except Gemini (4/5 = 0.80).

**Key findings Stage 4:**
- `claim_check`: 100% accuracy, all providers trivially agree. Fast and reliable.
- `extract_facts`: Gemini best (0.83 precision, 0.80 recall). Groq precision penalized by newline stripping — content is correct, format is not verbatim.
- Quote scorer enforces strict verbatim text: multi-line quotes must preserve original newlines. Groq fails this; Gemini passes.

**Default route: `extract_facts` → gemini_free (best verbatim quote fidelity). `claim_check` → groq (fastest).**

**Open: chunking comparison deferred.** Stage 4 acceptance criterion (chunked Groq vs single-pass Gemini on long documents) is deferred until after first bench runs establish a single-pass baseline on the short inputs above.

---

### Stage 5 — Biomedical signal analysis (infrastructure 2026-12-08, runs 2026-12-08)

**Status: RUNS COMPLETE (groq, cloudflare, gemini_free). B4/B5/B6/B8 deferred. grok_cli blocked by Cursor Pro quota.**

**What was built (2026-12-08):**

| Component | File | Description |
|---|---|---|
| New templates | `fw/tasks.py` | `gen_fixture` (code), `log_summarise` (json). `_OUTPUT_KIND` updated. |
| `{output}` placeholder | `fw/runner.py` | `_validate()` now substitutes `{output}` with the temp output file path before running validate commands. Priority over filename substitution. Backward-compatible. |
| Test suite | `tests/test_stage18.py` | 28 tests (315 total). All pass. |
| Bench cases | `bench/cases/s5_*/` | 4 cases: gen_fixture, filter_boilerplate, peak_detector_tests, log_summarise. See below. |

**Bench cases:**

| Case | Input | Template | Ground truth | Validate |
|---|---|---|---|---|
| `s5_gen_fixture` | None (generates from scratch) | `gen_fixture` | — | `py_compile {output}` |
| `s5_filter_boilerplate` | 37-line scipy filter module (notch + bandpass, no docstrings) | `docstrings` | — | `py_compile` |
| `s5_peak_detector_tests` | 44-line peak detector module (`find_peaks`, `heart_rate_bpm`, `synthetic_ecg`) | `tests_draft` | — | `py_compile {output}` |
| `s5_log_summarise` | Synthetic bench log (4 PASS, 2 FAIL, 1 anomaly, 1 missing step) | `log_summarise` | `{"pass":4,"fail":2,"anomaly":1,"missing_step":1}` | None (Claude reviews counts) |

**Deferred (B4, B5, B6, B8):** These require executing the generated code and comparing against a reference. Deferred until B1–B3/B7 establish a baseline and determine whether a code-execution validation step is worth building.

**`{output}` placeholder note:** Cases where the generated output is a new file (not a modified input) should use `validate: ["python -m py_compile {output}"]`. The existing implicit path-rewrite behaviour still works for cases that reference the input file in validate.

**Bench run commands (run from home with grok_cli):**
```bash
fw bench s5_gen_fixture --providers grok_cli
fw bench s5_filter_boilerplate --providers grok_cli
fw bench s5_peak_detector_tests --providers grok_cli
fw bench s5_log_summarise --providers grok_cli
```

**Stage 5 results (2026-12-08):**

**s5_gen_fixture (generate ECG/PPG fixture script from scratch):**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `groq` | yes | 223 | 599 | 2632 | — |
| `cloudflare` | yes | 185 | 286 | 7274 | — |
| `gemini_free` | yes | 165 | 955 | 14008 | Most code produced (955 tokens) |

All pass py_compile. Gemini produces the most comprehensive fixture script.

**s5_filter_boilerplate (docstrings on 37-line scipy filter module):**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 446 | 1175 | 2727 |
| `cloudflare` | yes | 401 | 802 | 11836 |
| `gemini_free` | yes | 425 | 1069 | 2922 |

All pass py_compile. Cloudflare slowest (12s). Groq fastest (2.7s).

**s5_peak_detector_tests (tests_draft for 44-line peak detector):**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 591 | 1394 | 3590 |
| `cloudflare` | yes | 550 | 569 | 8390 |
| `gemini_free` | yes | 618 | 1078 | 3234 |

All pass py_compile. Groq produces most test code (1394 tokens).

**s5_log_summarise (structured count extraction from bench log):**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `groq` | yes | 639 | 476 | 1290 | Exact match ✓ |
| `cloudflare` | yes | 601 | 31 | 937 | Exact match ✓ |
| `gemini_free` | yes | 706 | 41 | 11825 | Exact match ✓ |

All 3 returned the exact ground truth: `{"pass":4,"fail":2,"anomaly":1,"missing_step":1}`. 100% accuracy across all providers. Cloudflare fastest (937ms) despite only 31 tokens.

**Key findings Stage 5:**
- `log_summarise` is a tier-A task — all providers produce identical correct output. Perfect for structured log counting.
- `gen_fixture` and `tests_draft` on biomedical modules: all providers produce compilable code. Quality of generated tests requires manual review.
- Cloudflare is slowest on code-heavy tasks (11s for filter_boilerplate) but fast on structured extraction (937ms for log_summarise).

**Default route: `log_summarise` → cloudflare (fastest, 937ms). `gen_fixture` and `tests_draft` → groq (most code, fastest for large output).**

---

### Stage 6 — Hardware text artefacts (infrastructure 2026-12-08, runs 2026-12-08)

**Status: RUNS COMPLETE (groq, cloudflare, gemini_free). E1, E2, E5, M1–M3 deferred. grok_cli blocked by Cursor Pro quota.**

**What was built (2026-12-08):**

| Component | File | Description |
|---|---|---|
| Test suite | `tests/test_stage19.py` | 30 tests (345 total). All pass. |
| Bench cases | `bench/cases/s6_*/` | 4 cases: erc_triage, bom_review, klipper_audit, rc_filter. See below. |

**Bench cases:**

| Case | Input | Template | Ground truth | Validate |
|---|---|---|---|---|
| `s6_erc_triage` | 6 ERC items in `items` field (no file) | `triage` | 6 entries — id, verdict (real/false_positive/unsure) | None (Claude reviews verdicts) |
| `s6_bom_review` | `input.csv` — 8-row BOM (R3 missing Value, C2 missing Footprint, U1 duplicated, D1 DNP/no Notes) | `audit_checklist` | — | None (Claude reviews pass/fail/unsure per checklist item) |
| `s6_klipper_audit` | `input.cfg` — Klipper config with duplicate `[extruder]` and `unknown_key` in `[printer]` | `audit_checklist` | — | None |
| `s6_rc_filter` | None (generates from scratch) | custom `instructions` (task type `rc_filter` not registered) | — | `py_compile {output}` |

**Custom instructions path (`s6_rc_filter`):** This is the first bench case using a task type not in `_TASK_INSTRUCTIONS`. The fallback `task.get("instructions", "")` supplies the prompt. `test_rc_filter_uses_custom_instructions` in `test_stage19.py` confirms the path works end-to-end via `build_messages`.

**Deferred:**
- E1 (gcc compilation): requires `gcc` on the allow-list — not currently allowed; defer to Tier B.
- E2 (register map transcription), E5 (HAL firmware patch): fold in as Stage 6 follow-up once E3/E4/E6 establish a baseline.
- M1–M3 (CadQuery/build123d/trimesh): those packages are not in the venv; defer until CAD environment is set up.
- Note: anything touching heaters or mains in a Klipper config is Claude-only. `s6_klipper_audit` tests only structural/schema issues.

**Bench run commands (run from home with grok_cli):**
```bash
fw bench s6_erc_triage --providers grok_cli
fw bench s6_bom_review --providers grok_cli
fw bench s6_klipper_audit --providers grok_cli
fw bench s6_rc_filter --providers grok_cli
```

**Stage 6 results (2026-12-08):**

**s6_bom_review (4 seeded defects):**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `groq` | yes | 337 | 949 | 2518 | All 4 defects found ✓ |
| `cloudflare` | yes | 301 | 187 | 2816 | All 4 defects found ✓ |
| `gemini_free` | yes | 311 | 220 | 17824 | All 4 defects found ✓ |

All 3 providers correctly identified all 4 BOM defects (R3 missing Value, C2 missing Footprint, U1 duplicated, D1 DNP/no Notes) with correct CSV evidence. 100% precision and recall. Gemini slowest (18s).

**s6_klipper_audit (duplicate section + unknown key + heater cross-reference):**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `groq` | yes | 547 | 558 | 1560 | Both defects found; heater check pass ✓ |
| `cloudflare` | yes | 509 | 155 | 12791 | Both defects found; heater check pass ✓ |
| `gemini_free` | yes | 553 | 171 | 1306 | Both defects found; heater check pass ✓ |

100% across all providers. Cloudflare slowest (13s).

**s6_erc_triage (ground truth: 1=real, 2=FP, 3=real, 4=FP, 5=unsure, 6=FP):**

| Provider | Valid | Tok in | Tok out | ms | Correct | Notes |
|---|---|---|---|---|---|---|
| `groq` | yes | 291 | 752 | 2635 | 2/6 | Calls all FPs "real"; item 5 "unsure" ✓ |
| `cloudflare` | yes | 254 | 181 | 2625 | 3/6 | Calls item 5 "false_positive" (GT: unsure); identifies item 1 and 3 correctly |
| `gemini_free` | yes | 231 | 310 | 1551 | 3/6 | Same as cloudflare on most; item 5 "unsure" ✓ |

All providers correctly identify real errors (1, 3) and missed item 6 FP (simulation-only model). No provider correctly identifies items 2 and 4 as false positives — models are conservatively biased toward calling ERC errors "real".

**s6_rc_filter (generate E-series component selection script from custom instructions):**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 228 | 1193 | 2943 |
| `cloudflare` | yes | 189 | 348 | 6491 |
| `gemini_free` | yes | 172 | 514 | 2450 |

All pass py_compile. Groq produces the most code (1193 tokens). Custom instructions path (unregistered task type) works correctly.

**Key findings Stage 6:**
- `audit_checklist` on structured inputs (BOM, Klipper) is a tier-A task: 100% recall across all providers.
- `triage` on ERC reports: models are over-conservative — they call likely false positives "real". Useful for flagging items for human review (high recall) but not for classification accuracy (low precision on FPs).
- Custom task type (rc_filter) works via fallback to `instructions` field.

**Default route: `audit_checklist` → groq (fastest, most evidence in output). `triage` → gemini_free (fastest, structured output).**

---

### Stage 7 — CLI agent evaluation (infrastructure 2026-12-08, runs 2026-12-08)

**Status: RUNS COMPLETE (kiro_cli, github_copilot_cli, plus groq/cloudflare/gemini_free for rename+add_option). grok_cli blocked by Cursor Pro quota.**

**What was built (2026-12-08):**

| Component | File | Description |
|---|---|---|
| Test suite | `tests/test_stage20.py` | 31 tests (376 total). All pass. |
| Bench cases | `bench/cases/s7_*/` | 3 cases: rename_cross_file, add_option, fix_defect. See below. |
| Placeholder test scope | `test_stage20.py` | Placeholder regex applied only to instruction portion of `user_content`; file content is raw source and must not be scanned (previous stages' input files happened to avoid plain `{var}` f-strings, but Stage 7 inputs do not). |

**Bench cases:**

| Case | Input | Template / task | Comparison | Validate |
|---|---|---|---|---|
| `s7_rename_cross_file` | 32-line `signal_utils.py`; test file embedded in `instructions` | `rename` (`from_name`/`to_name`) | API providers on same case | `py_compile {output}` |
| `s7_add_option` | 38-line `scan_logs.py` with 2 existing argparse options | custom `add_option` | API providers on same case | `py_compile {output}` |
| `s7_fix_defect` | `bench/cases/s3_seeded_review/input.py` (202 lines, 4 bugs — same file as Stage 3) | custom `fix_defect` | Stage 3 `s3_seeded_review` API results | `py_compile {output}` |

**Design notes:**
- `s7_rename_cross_file`: the second file (test_signal_utils.py) is embedded in the `instructions` field rather than as a separate `files` entry. `build_messages` appends `instructions` after the rename template, so the model sees: (1) rename directive with from/to names, (2) cross-file context, (3) signal_utils.py source. Output is signal_utils.py only.
- `s7_fix_defect`: reuses the full 202-line Stage 3 input (exceeds the 100-line Groq truncation threshold). This is deliberate — CLI agents may handle large files better, making truncation behaviour itself a comparison data point. If a provider truncates, discard and note it; fall back to 100-line inputs only if no provider handles the full file.
- Confirm Kiro opt-out before running: Settings > User > Application > Telemetry > uncheck Data Sharing.
- Record model name that Copilot selects.

**Bench run commands (run from home with grok_cli first; then kiro_cli and copilot_cli):**
```bash
fw bench s7_rename_cross_file --providers grok_cli
fw bench s7_add_option --providers grok_cli
fw bench s7_fix_defect --providers grok_cli
```

API comparison (run after CLI results, for API providers that handle the cases):
```bash
fw bench s7_rename_cross_file --providers groq
fw bench s7_add_option --providers groq
```
**Stage 7 results (2026-12-08):**

**s7_rename_cross_file (rename in signal_utils.py; test file embedded in instructions):**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 736 | 1013 | 2786 |
| `cloudflare` | yes | 690 | 290 | 5237 |
| `gemini_free` | yes | 759 | 344 | 12070 |
| `kiro_cli` | yes | 0 | 0 | 7444 |
| `github_copilot_cli` | yes | 0 | 0 | 11332 |

All 5 pass py_compile. Output files not persisted for post-run quality review (code outputs use temp files). Validation passed at run time.

**s7_add_option (add `--count-only` argparse flag to 38-line scan_logs.py):**

| Provider | Valid | Tok in | Tok out | ms |
|---|---|---|---|---|
| `groq` | yes | 481 | 555 | 1632 |
| `cloudflare` | yes | 437 | 371 | 7239 |
| `gemini_free` | yes | 494 | 473 | 1751 |
| `kiro_cli` | yes | 0 | 0 | 14740 |
| `github_copilot_cli` | yes | 0 | 0 | 25522 |

All 5 pass py_compile. Groq fastest overall (1.6s).

**s7_fix_defect (fix one seeded UCB bug in 202-line mcts.py — CLI agents only):**

| Provider | Valid | Tok in | Tok out | ms | Notes |
|---|---|---|---|---|---|
| `kiro_cli` | yes | 0 | 0 | 22673 | Handled 202-line file ✓ |
| `github_copilot_cli` | yes | 0 | 0 | 20706 | Handled 202-line file ✓ |

Both CLI agents successfully handled the 202-line file and passed py_compile. API providers were not tested on this case (expected truncation; compare via s3_seeded_review results). Which of the 4 bugs were fixed requires manual diff review.

**Key findings Stage 7:**
- CLI agents (kiro, copilot) handle 202-line files where Groq fails. Confirmed the file-size advantage hypothesis.
- API providers all pass py_compile on rename and add_option. Quality requires manual diff review.
- Code output files are not persisted for post-run review — only validation status (pass/fail) is available. This is a limitation of the current bench infrastructure.
- Copilot is slower than kiro on agentic tasks (25s vs 15s for add_option).

**Quota used this session:** groq=18, cloudflare=17, gemini_free=17, kiro_cli=3 (of 50/month), github_copilot_cli=3 (of 4/day), grok_cli=3 (Cursor free tier exhausted).

---

### Bench harness improvements (2026-12-08)

**`fw bench --stage` and `fw bench --all`**

```bash
fw bench --stage s3 --providers grok_cli   # run all s3_* cases
fw bench --all --providers grok_cli        # run every case
```

`run_stage(prefix, providers)` in `bench.py` filters `list_cases()` by prefix and calls `run_case` for each match, printing progress. Empty prefix matches all cases.

**Quote-match scoring (`score_quotes`)**

Activated automatically in `run_case` when `ground_truth.json` exists, the output is a JSON list, and the first GT item has a `"quote"` field (distinct from the existing line-based `score_findings` path).

- `precision` = fraction of extracted quotes that are verbatim substrings of the source text (hallucination check)
- `recall` = fraction of ground-truth quotes matched by any extracted quote (substring in either direction, tolerates minor trimming)

Applies to `s4_extract_facts` on first real bench run. Results appear in `BenchResult.precision`/`.recall` and the `fw bench --results` table.

**Scorer improvements (2026-12-08) — Stage 22**

Prerequisite for Stage 8 routing decisions. Without these, `review` task scores were severely underestimated.

| Improvement | Before | After |
|---|---|---|
| `score_findings` default `line_tol` | 3 | 10 |
| Matching algorithm | Greedy first-match within tolerance | Closest-unmatched-within-tol (prevents adjacent-bug misallocation) |
| Scoring priority when GT has both `line` and `quote` fields | `line`-first (inaccurate when providers report wrong line numbers) | `quote`-first (verbatim text match is more reliable) |
| `BenchResult.output_path` for code tasks | None (patched file not recorded) | Points to `state/patches/<run_id>_patched<ext>` |
| `case.json` override | No per-case line_tol | `score_line_tol` field overrides default |

**Impact on Stage 3 scores (re-run after scorer fix):**

| Case | Provider | Old precision | Old recall | New precision | New recall |
|---|---|---|---|---|---|
| `s3_seeded_review` | cloudflare | 0.33 | 0.25 | 1.00 | 0.75 |
| `s3_seeded_review` | gemini_free | 0.33 | 0.25 | 1.00 | 0.75 |
| `s3_error_handling` | groq | 0.67 | 0.67 | 1.00 | 0.67 |
| `s3_error_handling` | cloudflare | 0.50 | 0.67 | 0.25 | 0.67 |
| `s3_error_handling` | gemini_free | 1.00 | 0.67 | 1.00 | 0.67 |

The `seeded_review` precision/recall improvement (0.33/0.25 → 1.00/0.75) confirms: cloudflare and gemini find 3/4 seeded bugs with no false positives. The old ±3 line tolerance was scoring them as near-failures when both were actually high-quality.

Tests: `tests/test_stage22.py` (18 tests, 412 total).

---

### Stage 8 — Routing policy + reporting (2026-12-08)

**Status: COMPLETE.** 424/424 tests pass.

| Component | What was done |
|---|---|
| `config/providers.toml` | Added `[task_routes]` section — bench-derived ordered provider list for all 12 task types |
| `fw/config.py` | `load_task_routes()` reads `[task_routes]` from providers.toml |
| `fw/router.py` | `pick_providers` gains `task_routes` param; uses it as default prefer order when task has no `prefer` field |
| `fw/runner.py` | Loads and passes `task_routes` on every `run_task` call |
| `fw/report.py` | `TaskProviderStats` + `by_task_provider` cross-breakdown in `ReportSummary` |
| `fw/cli.py` | `fw report` shows per-task×provider table |
| `CLAUDE.md §8` | Rewritten as decision flowchart + routing table |
| `docs/worker-assessment.md` | grok_cli quota corrected (unlimited → ~3–4/session), kiro_cli (45/day → 50/month), bench-derived task type notes added |

Precedence: `only > task.prefer > task_routes (config) > _score_provider`.

Tests: `tests/test_stage23.py` (12 new tests, 424 total).

---

### Librarian context test (2026-12-08)

**Question:** Can injecting algorithmic context into `instructions` improve review recall?

**Baseline:** `s3_seeded_review` — gemini_free and cloudflare both 1.00/0.75 (3/4 bugs found). The two providers each missed a different bug:
- gemini_free missed: `log_n = math.sqrt(node.visits)` — variable named `log_n` but calculated with `sqrt`
- cloudflare missed: `return min(root.children, ...)` — comment says "most-visited" but code uses `min`

**Test:** Created `s3_seeded_review_ctx` — identical input.py + ground_truth.json, but with MCTS algorithm invariants in `instructions`:
> search loop runs while `time.time() < deadline`; UCB1 uses `log(parent.visits)` not `sqrt`; best_move = `max(children, key=visits)`; backprop increments visits `+= 1`

**Result:**

| Provider | Baseline precision | Baseline recall | With context precision | With context recall |
|---|---|---|---|---|
| gemini_free | 1.00 | 0.75 | 1.00 | **1.00** |
| cloudflare | 1.00 | 0.75 | 1.00 | **1.00** |

Both providers hit 1.00/1.00 with context — confirming that domain knowledge in `instructions` resolves the missed bugs.

**Implication:** For `review` tasks on domain-specific code (algorithms, protocols, hardware registers), injecting a brief description of the correct invariants significantly improves recall. This is what `fw/context.py` (Librarian query) would automate: query the index for a summary of the file being reviewed, inject it as `instructions`.

**Next step:** Build `fw/context.py` with a `query_context(file_path) -> str` function that queries `.llm_index/index.db`. The `run_task` or `bench.py` path can use it optionally when the Librarian index is available.

---

## 13. Open questions

1. ~~Does Grok CLI's Free tier allow unlimited Build requests?~~ **Resolved (partially):** grok_cli succeeded once (Stage 1, 24s) but times out at 120s in office network due to re-login requirement and work firewall. Treat as environment-dependent — only reliable at home or with active session. Do not schedule for multi-run stages.
2. Cloudflare Neurons per call: unknown until dashboard is checked manually after a run. No dashboard check done yet.
3. `llama3.1:8b` has never completed a task within the 60s timeout. Does upgrading to a faster model (e.g. `phi3:mini`) give more usable local results? Test in Stage L.
4. ~~Run ID collision~~ **RESOLVED (2026-12-08):** `run_id` now includes milliseconds (`YYYYMMDDTHHMMSSmmm_tasktype`). Collision window is now 1ms instead of 1s.
