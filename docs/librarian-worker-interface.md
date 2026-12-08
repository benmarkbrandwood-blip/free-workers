# Librarian–Worker Interface

**Status:** `fw/context.py` built and tested (2026-12-08). Manual use only — not yet auto-wired into `run_task`.

---

## What it is

The Librarian maintains a SQLite index (`.llm_index/index.db`) of summaries of project documents. The free worker system can query that index and inject the retrieved summary into a task's `instructions` field before the prompt goes to a provider.

This matters because free-tier models reviewing domain-specific code (algorithms, hardware protocols, signal processing) find surface-level issues but miss bugs that require knowing what the code is *supposed* to do. Injecting a brief correct description of the algorithm's invariants gives the model enough context to catch contradictions between the code and its specification.

---

## Bench evidence

**Task:** Code review of `bench/cases/s3_seeded_review/input.py` — a 202-line UCT-based Monte Carlo Tree Search implementation with four deliberately seeded bugs.

**Without context** (`s3_seeded_review`):

| Provider | Precision | Recall | Bugs found |
|---|---|---|---|
| gemini_free | 1.00 | 0.75 | 3/4 — missed `math.sqrt` where `math.log` required |
| cloudflare | 1.00 | 0.75 | 3/4 — missed `min` where `max` required |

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

## Limitations

**The Librarian only indexes what it has seen.** Currently it indexes project docs (`docs/`), not source code files. For context injection to work automatically on arbitrary source files, either:
- The source file has inline docstrings that describe its invariants (the Librarian could index those), or
- A separate document (spec, README, algorithm notes) exists that the Librarian has indexed and that describes the file's behaviour.

**Summaries are short** (~200–400 characters). They give algorithm-level context, not line-by-line specification. This is usually enough for review; it's not enough to replace the actual source.

**False-context risk.** If the injected summary is wrong (e.g. the Librarian summarised an older version), it could mislead the model into missing real bugs or inventing false positives. Always use a fresh Librarian index (`librarian index free-workers`) before review runs.

---

## Auto-wiring plan (not yet built)

Automatic context injection for `review` tasks in `run_task`:

```python
# fw/runner.py — proposed addition in run_task()
if task.get("task") == "review" and files:
    from fw.context import query_context
    ctx = query_context(files[0])
    if ctx and not task.get("instructions"):
        task = dict(task)
        task["instructions"] = ctx
```

Gating on `task.get("task") == "review"` keeps it targeted — there's no benefit for code/text output tasks. Gating on `not task.get("instructions")` prevents overwriting explicit caller-provided context.

This is deferred until the Librarian is confirmed to index source files in this project, so there's something to query. Until then, inject manually when you have domain context to add.
