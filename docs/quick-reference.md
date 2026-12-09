# Free Workers — Quick Reference

> Machine-readable cheat sheet for Claude sessions. Covers routing rules,
> line limits, max_tokens, task types, fw accept workflow, and cross-project usage.
> Search terms: routing, line limit, max_tokens, gemini, groq, cloudflare, kiro,
> pending, fw accept, task type, provider, quota, truncation, sensitivity, P0 P1 P2.

---

## Provider line limits and max_tokens (empirically tested 2026-12-09)

| Provider | Line limit | max_tokens needed |
|---|---|---|
| groq | ~80 lines | default (2000) |
| gemini_free | 1000+ lines | ~10×lines (8000 for 500 lines, 16000 for 1000+) |
| cloudflare | unknown — treat as gemini_free until tested | — |
| kiro_cli | no limit observed | n/a |

**Rule:** The bottleneck is `max_tokens`, not the context window. For files >400 lines,
set `"max_tokens": 8000` (up to ~500 lines) or `16000` (larger). Never pin Groq on
files >80 lines.

---

## Task types and default routing

| Task type | First choice | Fallbacks | Output kind |
|---|---|---|---|
| docstrings | gemini_free | cloudflare, groq | code (patch) |
| rename | groq | cloudflare, gemini_free | code (patch) |
| type_hints | gemini_free | cloudflare, groq | code (patch) |
| tests_draft | gemini_free | groq, cloudflare | code (patch) |
| review | gemini_free | cloudflare | json |
| audit_checklist | groq | cloudflare, gemini_free | json |
| extract_facts | gemini_free | cloudflare | json |
| log_summarise | groq | cloudflare, gemini_free | text |
| triage | cloudflare | gemini_free, groq | json |
| summarise | gemini_free | groq, cloudflare | text |
| alternatives | groq | gemini_free, cloudflare | text |
| fix_defect | kiro_cli | github_copilot_cli | code (patch) — allow_scarce required |
| web_search | kiro_cli | — | text — allow_scarce required |

---

## Workflow by output kind

**Code (patch) tasks** — docstrings, rename, type_hints, tests_draft, fix_defect:
1. `fw_run(task)` or `fw run <task_type> <file>`
2. `fw_review(run_id)` — read the diff
3. `fw_apply(run_id)` — apply if correct; run tests after
4. `fw_discard(run_id, discard_reason="...")` — discard if wrong

**Text/JSON tasks** — summarise, web_search, audit_checklist, extract_facts, log_summarise:
1. `fw_run(task)` or `fw run <task_type> <file>`
2. `fw_review(run_id)` — read the output
3. `fw_accept(run_id)` — mark as accepted (resolves pending state)
4. `fw_discard(run_id, discard_reason="...")` — discard if wrong

**Pending state:** A run is pending when status=ok but neither `applied_at`,
`accepted_at`, nor `discarded_at` is set. Always resolve with accept, apply, or discard.

---

## CLI shorthand

```bash
fw run docstrings fw/config.py                    # task_type + file (no JSON needed)
fw run summarise fw/report.py                     # text output → fw accept
fw run web_search --allow-scarce --instructions "query text"
fw run docstrings fw/runner.py --only gemini_free --max-tokens 8000  # not supported yet — use JSON
```

For large files, use a JSON task file with explicit `max_tokens`:
```json
{"task": "docstrings", "files": ["fw/runner.py"], "sensitivity": "P2", "only": "gemini_free", "max_tokens": 8000}
```

---

## Privacy levels

| Level | Allowed providers | When to use |
|---|---|---|
| P0 | local_ollama only | Secrets, credentials, private keys, production configs |
| P1 | local_ollama, groq | Private hobby/work code, anything not public |
| P2 | any provider | Open source, public repos, stdlib, examples |

Default for unlabelled tasks: **P0** (most restrictive). Always set `"sensitivity": "P2"` explicitly for public code.

---

## Quality warnings to watch for

- **noop**: output identical to input — worker made no changes (file already satisfies task)
- **consecutive docstrings**: worker added a docstring without removing the existing one-liner — will add a stray string literal
- **truncation**: diff removes large sections — groq hit its line limit; discard and retry with gemini_free or raise max_tokens

---

## Cross-project usage

From any project session that has the Librarian MCP configured:
```
mcp__librarian__search("free-workers", "routing rules")
mcp__librarian__search("free-workers", "line limits max_tokens")
mcp__librarian__search("free-workers", "task type pending accept")
```

The free-workers MCP server (`python -m fw.mcp_server`) exposes 6 tools:
`fw_run`, `fw_status`, `fw_review`, `fw_apply`, `fw_discard`, `fw_accept`.
Add it to `.claude/settings.json` in any project to use workers from that session.
