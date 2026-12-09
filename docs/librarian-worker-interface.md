# Librarian–Worker Interface

**Status:** `fw/context.py` built and tested (2026-12-08). Manual use only — not yet auto-wired into `run_task`.

---

## What it is

The Librarian maintains a SQLite index (`.llm_index/index.db`) of summaries of project documents. The free worker system can query that index and inject the retrieved summary into a task's `instructions` field before the prompt goes to a provider.

This matters because free-tier models reviewing domain-specific code (algorithms, hardware protocols, signal processing) find surface-level issues but miss bugs that require knowing what the code is *supposed* to do. Injecting a brief correct description of the algorithm's invariants gives the model enough context to catch contradictions between the code and its specification.

---

## Bench evidence

**Task:** Code review of `bench/cases/s3_seeded_review/input.py` — a 202-line UCT-based Monte Carlo Tree Search implementation with four deliberately seeded bugs.

**Without context** (`s3_seeded_review`, bench 2026-12-09, 3× repeats each):

| Provider | Precision | Recall | Bugs found |
|---|---|---|---|
| gemini_free | 1.00 | 1.00 | 4/4 — consistent across all 3 runs |
| cloudflare | 1.00 | 0.75 | 3/4 — missed `min` where `max` required (all 3 runs) |
| groq | —  | — | High latency variance (53 s ± 52 s) — excluded from review routes |

Both missed bugs involve knowing the MCTS algorithm. The variable was even named `log_n` but calculated with `math.sqrt` — a name/code contradiction that the models didn't catch without knowing the UCB1 formula.

**With context** (`s3_seeded_review_ctx`), adding this to `instructions`:
```
search loop runs while time.time() < deadline; UCB1 uses log(parent.visits)
not sqrt; best_move = max(children, key=visits); backprop increments visits += 1
```

| Provider | Precision | Recall | Improvement |
|---|---|---|---|
| gemini_free | 1.00 | **1.00** | +0.25 recall |
| cloudflare | 1.00 | **1.00** | +0.25 recall |

---

## How the interface works

```
Librarian index                       fw/context.py
.llm_index/index.db  ──query_context()──▶  summary string
     ▲                                           │
     │                                           ▼
  librarian index                     task["instructions"]
  free-workers                                   │
  (runs separately)                              ▼
                                       fw/runner.py ──▶ provider prompt
```

The Librarian runs independently and indexes project docs into `.llm_index/index.db`. `query_context(file_path)` queries that table by path (with three fallback strategies: exact absolute path, resolved relative path, 2-component suffix match). It returns the summary string or `""` if the file isn't indexed.

---

## Using it now (manual)

```python
from fw.context import query_context

task = {
    "task": "review",
    "files": ["src/mcts.py"],
    "sensitivity": "P2",
}

ctx = query_context("src/mcts.py")
if ctx:
    task["instructions"] = ctx

# then fw_run(task) or run_task(task, ...)
```

Or in a bench case, add `"instructions"` directly to `case.json`:

```json
{
  "task": "review",
  "files": ["bench/cases/s3_seeded_review_ctx/input.py"],
  "sensitivity": "P2",
  "instructions": "UCB1 uses log(parent.visits); best_move = max visits child; backprop increments."
}
```

---

## When context helps

| Situation | Value |
|---|---|
| Reviewing algorithm code (MCTS, PID, filters, protocols) | High — model needs invariants to spot wrong operations |
| Reviewing hardware register maps or FSMs | High — register semantics are not in the code |
| Reviewing signal processing pipelines | Medium — domain operations (FFT, windowing) may be misused silently |
| Reviewing generic application/CRUD code | Low — bugs are usually visible from the code alone |
| Rename, docstrings, type_hints tasks | None — context doesn't improve structural tasks |

Context is most valuable when: the bug is a _wrong choice of operation_ (log vs sqrt, min vs max, += vs -=) in domain-specific code, and the correct choice is documented somewhere the Librarian has indexed.

---

## Fallback: Python AST docstring extraction

When the Librarian has no entry for a `.py` file, `query_context` falls back to extracting docstrings directly from the file using Python's `ast` module. No network call, no LLM, no index required.

Format returned:
```
<module docstring first line>
<ClassName>: <class docstring first line>
<ClassName>.<method>(): <method docstring first line>
<function>(): <function docstring first line>
```

Example output for the MCTS bench file:
```
ai/mcts.py — UCT-based Monte Carlo Tree Search for Nine Men's Morris.
MCTS: UCT Monte Carlo Tree Search for Nine Men's Morris.
MCTS.choose_move(): Run MCTS and return the chosen move for self.color.
MCTS._best_child(): UCT selection. Sign adapts to whose turn it is at node.
MCTS._backpropagate(): Walk up to root updating visit counts and cumulative value.
```

The `_backpropagate` docstring "updating visit counts" directly contradicts `visits -= 1` in the code — a reviewer seeing both catches the bug.

Dunder methods (`__init__`, etc.) are skipped. Private methods with a leading underscore are included because they often carry the most precise invariants.

**Precedence:** Librarian index wins over AST extraction when both are available.

---

## Limitations

**The Librarian only indexes docs/ markdown.** The docstring extraction fallback covers `.py` files, but non-Python source files (C, VHDL, CSV, etc.) have no fallback. For those, inject context manually or write a brief spec doc and register it in `docs/_docs_index.md`.

**Docstrings describe intent, not correctness.** If docstrings are themselves wrong or missing, the fallback returns little. The fallback only helps when developers have written accurate docstrings.

**False-context risk.** If the injected summary is wrong (e.g. a stale Librarian entry), the model could miss real bugs. Always use a fresh Librarian index (`librarian index free-workers`) before batch review runs.

---

## Feeding back into the Librarian

The `_extract_py_docstrings()` function in `fw/context.py` is reusable. The Librarian project could call it when indexing Python source files, populating `doc_summaries` with docstring-based summaries for every `.py` in the project. This would:
- Let `query_context` find them in step 1 (Librarian index) rather than the fallback
- Make the summaries persistent and queryable via `librarian search`
- Allow the Librarian's stale-detection to flag them when source files change

This would require a change in the Librarian project's indexing logic to include `.py` files and call `_extract_py_docstrings` (or an equivalent) rather than an LLM summary for source files.

---

## Auto-wiring (implemented)

Context injection is live in `fw/runner.py` for analysis tasks:

```python
_CONTEXT_TASKS = {"review", "extract_facts", "audit_checklist"}
if task.get("task") in _CONTEXT_TASKS and files and not task.get("instructions"):
    from fw.context import query_context
    ctx = query_context(files[0])
    if ctx:
        task = dict(task)
        task["instructions"] = ctx
```

- `review`, `extract_facts`, `audit_checklist` — domain knowledge improves analysis
- Skipped for code/text output tasks (`docstrings`, `rename`, `type_hints`, etc.)
- Explicit `instructions` in the task are never overwritten
- Safe no-op when `query_context` returns "" (file not indexed, no docstrings)
