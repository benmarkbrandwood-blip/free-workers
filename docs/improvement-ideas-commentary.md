# Improvement Ideas — Commentary on FW-7 through FW-14

Status as of 2026-12-09:

| Item | Status |
|---|---|
| FW-1 (retry on truncation) | ✓ v0.1.8 |
| FW-2 (P1 routing) | ✓ v0.1.9 — P1 tasks routed to groq/cloudflare |
| FW-3 (finish_reason truncation) | ✓ v0.1.8 |
| FW-4 (scarce filter) | ✓ v0.1.9 |
| FW-5 (advisory metrics) | ✓ v0.1.8 |
| FW-6 (health persistence + GPU lock) | ✓ v0.1.9 |
| FW-7 (verifiers: AST, quote, line-count) | ✓ v0.1.8–v0.1.11 |
| FW-8 (ensemble merge) | ✓ v0.1.12 — `fw run --ensemble`; `fw/ensemble.py` |
| FW-9 (learned routing) | ✓ v0.1.12 — `fw report --routes` (read-only stats; auto-route after ≥8 runs/bucket) |
| FW-10 (fw batch) | ✓ v0.1.11 |
| FW-11 (constraints/conventions fields) | ✓ v0.1.10 |
| FW-12 (repeats + smoke bench) | ✓ v0.1.10 |
| FW-13 (Librarian bridge) | Partial — context injection auto-wired (v0.1.9); bridge on Librarian side (LB-11) pending |
| FW-14 (small things) | Partial — multi-file guard ✓ v0.1.9; runner refactor deferred |

---

## FW-7. Run-time verifiers (Highest leverage)

**Verdict: implement next, in stages.**

The Brown et al. result is well-grounded: retries only pay when you can tell a good result from a bad one. The current retry loop is blind — it restarts on validation failure but has no semantic check. FW-7 fixes that.

**Recommended order inside FW-7:**

1. **Line-count guard** — already done in v0.1.8 as part of FW-3 (rejects output shorter than 70% of input for `docstrings`, `type_hints`, `rename`).
2. **AST-equivalence check** — parse original and output, strip docstrings/annotations with the `_normalise()` sketch from the document, compare `ast.dump`. This is the highest-value check: a provably safe docstring run means Claude only needs to sample a few docstrings rather than read the diff end-to-end.
3. **Quote verification for JSON tasks** — `review`, `audit_checklist`, `extract_facts` already ask for verbatim quotes; drop findings whose quote is not found in the input (whitespace-normalised). This catches hallucinated quotes before they reach Claude.
4. **Test-draft sanity** — `pytest --collect-only` and a dry run against unchanged code. Lower priority since `tests_draft` runs are already reviewed manually.

**Where to implement:** `fw/validate.py` already has the validation framework. Add a `verify_code_output(task, original, patched)` function that returns `(passed, reason)` and call it from `runner.py` between extracting the code block and calling `_validate`. Keep it in the same file as the existing validation commands so it is easy to audit.

**The `--trust-verified` mode** can come later and must stay opt-in. Never auto-apply without it; never apply to P0 files or security code even with it.

---

## FW-8. Merged ensemble for review tasks

**Verdict: worth a controlled bench experiment; not ready to ship.**

The document's s3 bench result (Cloudflare + Gemini union recall = 1.00 at precision 1.00) is promising but is one case. Run the s3 bench at `--repeats 3` with three providers before committing to the merge logic.

**What to do now vs. later:**

- *Now:* `run_council` already fans out to multiple providers; it just returns raw results. The merge logic (group by normalised quote, keep one entry per group with `agreed_by` list) is about 30 lines and can live in `fw/report.py` or a new `fw/ensemble.py`.
- *Later:* only after bench evidence. The document is right that a 10-minute experiment is worth more than theoretical argument.

**Advisory tasks:** keep them independent and strip provider names before Claude synthesises. The document's caution about same-family judges is correct — a free-tier Gemini judging a Groq response is fine; Groq judging Groq is not.

**Quota cost:** an ensemble doubles or triples quota spend per run. Gate it behind `--ensemble N` and document the cost clearly. Never make it the default.

---

## FW-9. Learned routing

**Verdict: good design, needs 8+ verified runs per bucket first.**

The cascade approach (FrugalGPT/AutoMix) makes sense in principle. `report.py` already has `TaskProviderStats`, which is exactly the data the lower-confidence-bound scorer needs. The main risk is that most buckets will have far fewer than 8 runs for a long time, so the learned route will just be the static route for most tasks.

**Practical first step:** add `fw report --routes` now (it is read-only and low risk), so Ben can see the current stats per `(task, provider)` and spot when the static table is wrong. The routing decisions stay manual until there is enough data.

**The 10% exploration budget** is a good idea and mirrors what the Groq-first static route already does accidentally (Groq is fastest and cheapest so it gets most calls, but failures route to Gemini, which gathers data). Making it explicit prevents Gemini's stats from drifting to zero once Groq's rate is high.

---

## FW-10. `fw batch`

**Verdict: high value, implement after FW-7.**

CLAUDE.md section 9 already describes the batch patterns that work. The document's design is sound:

- `--dry-run` first (lists files, quota estimate, skip reasons) is essential — without it, a batch command that hits quota mid-run leaves a half-processed state.
- The AST pre-filter (skip files with fully-documented functions) is cheap and should be first, before any quota check.
- The per-provider semaphore respects the existing `QuotaTracker`, so quota safety is handled.
- The manifest (one `fw review` for N files) is where the real token saving happens for Claude.

**Dependency:** FW-7 should come first, because the manifest only saves Claude review effort if the verifier can say "these N files have AST-equivalent output — spot check two".

**Files changed:** `fw/cli.py` (new `fw batch` subcommand), `fw/runner.py` (batch loop + semaphore), `fw/patches.py` (combined diff). No new modules needed.

---

## FW-11. Prompt loop with structured context

**Verdict: implement the `constraints` and `conventions` fields now; the auto-inject from `fw prompts` after some bench data.**

Adding `constraints` and `conventions` to the task schema is two lines in `tasks.py` and one block in `build_messages()`. That is worth doing immediately since it unblocks any task where Claude needs to pass a rule to the worker ("do not rename public API", "use Google-style docstrings").

The auto-inject from discard reasons is clever but should be measured. The Gloaguen et al. finding (repo-level context files raised cost 20% with no general gain) argues for keeping the injected block small (constraints and invariants only) and testing it on the bench before shipping.

**Where to implement:** `fw/tasks.py:build_messages()` — add a block at the top of the user message rendered only when `constraints` or `conventions` is non-empty. Gate the auto-inject behind a flag (`--prompt-from-history`) until there is bench evidence it helps.

---

## FW-12. Statistical honesty in the bench

**Verdict: implement `--repeats` and a smoke subset now; they are low risk and high value.**

`fw bench --repeats 3` is 10 lines in `fw/bench.py`. The mean-and-range display makes the existing bench scores trustworthy instead of lucky single shots.

The smoke subset (five cheap, fast cases) run nightly is the most valuable item in the whole list for the long run. Provider drift is real — SambaNova went from free to HTTP 402, OpenRouter stopped returning content, Cerebras dropped. A nightly smoke run would have caught those within a day instead of on the next manual bench pass.

**How to set it up:** tag five bench cases with `"smoke": true` in their `case.json`, add `fw bench --smoke` to run only those, and wire up a systemd timer (or a cron entry) that runs `fw verify && fw bench --smoke` and writes the result to `state/smoke-latest.json`. `fw status` can then show the last smoke result alongside quota.

---

## FW-13. Librarian bridge

**Verdict: do the two prep items now, build the bridge only after the context-injection experiment.**

**Item 1 (bench re-run):** the s3 context-injection bench result used hand-written context that stated the correct behaviour. That is a best-case test, not a realistic one. Re-run with context derived from the unmodified file's docstrings and doc sections — the way Librarian would actually produce it. If recall still rises, the bridge is worth building. If it does not, we save a sprint.

**Item 2 (`fw/context.py` path fix):** this is a one-line fix (`Path(__file__).parent.parent` or an env variable for the index path). It should be fixed regardless of whether the bridge is built, because the current behaviour silently returns no context when `fw` is run from any directory other than the project root.

**The contract (`librarian context-pack ...`):** this is the right design — a stable CLI interface that both projects can rely on without either reading the other's SQLite. It belongs on the Librarian side. See Librarian item LB-11 when that is implemented.

---

## FW-14. Small things

**OpenRouter null content:** worth a 10-minute test. Try `max_tokens=4000` and check whether the response has a `reasoning` field consuming the budget. If that fixes it, re-enable OpenRouter behind the FW-7 quote verifier (so hallucinated content fails fast). Keep it at P2 and treat it as a bonus provider, not a primary one.

**`runner.py` code duplication:** the document's `_finish(output_kind, text, ...)` refactor is correct. The CLI and API paths share the same text/JSON/code branches. This becomes important when FW-7, FW-8, and FW-10 each need to touch those branches — a single function means one change instead of two. Plan: do this refactor when the first of those three items is implemented, not before.

**Test naming:** grouping by module (`test_router.py`, `test_quota.py`) is better for navigation. No mass rename needed — just apply the convention to new tests from now on. The stage files stay as they are (they document the build history).

**Key rotation:** CLAUDE.md already notes the keys were shared in a chat session. Rotate them before the next session that uses a provider. Do not log the new values anywhere.

**Multi-file tasks:** `runner.run_task` silently ignores `files[1:]`. The right fix is a `ValueError` with a clear message ("multi-file tasks not supported; pass one file per run"). Add it to `runner.py` before the routing logic, with a matching test.

---

## What not to build (from the document, confirmed)

- No worker-to-worker debate loops. Single-family debate does not beat self-consistency.
- No LLM judge from the same family as the output it scores.
- No auto-apply by default; `--trust-verified` stays opt-in, AST-proven changes only.
- No paid fallback, no second account per provider.
- No new providers on a blog list alone — verify with `fw verify` and a bench pass first.

---

## Suggested next session order

| Step | Item | Effort |
|---|---|---|
| 1 | FW-7: AST-equivalence check for `docstrings`/`type_hints`/`rename` | S |
| 2 | FW-7: Quote verification for JSON tasks (`review`, `audit_checklist`, `extract_facts`) | S |
| 3 | FW-12: `fw bench --repeats 3` and smoke subset | S |
| 4 | FW-14: `runner.py` multi-file error; `context.py` path fix | S |
| 5 | FW-10: `fw batch` (depends on FW-7 for the manifest value) | M |
| 6 | FW-11: `constraints`/`conventions` task fields | S |
| 7 | FW-8: bench experiment first (3 providers × 3 repeats on s3 cases) | M |
| 8 | FW-13: Librarian context-injection re-run, then bridge if it shows gain | M |
| 9 | FW-9: `fw report --routes`; learned routing once 8+ runs/bucket | M |
| 10 | FW-6: GPU lock context manager (coordinate with Librarian LB-5) | S |
| 11 | FW-2: privacy and scarcity gates (needs policy decisions first) | M |
| 12 | FW-14 housekeeping: OpenRouter test, key rotation | S |
