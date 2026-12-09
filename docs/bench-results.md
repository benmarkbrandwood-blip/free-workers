# Bench Results Log

Records of `fw bench` runs. Add a row whenever a new provider or case is benchmarked.

---

## 2026-12-06 — Stage 1 baseline (s1_docstrings)

**Case:** `s1_docstrings` (single run each)  
**Providers:** groq, gemini_free, cloudflare, kiro_cli, github_copilot_cli, grok_cli, local_ollama

| Provider | OK/N | PASS | Latency (ms) | Notes |
|---|---|---|---|---|
| groq | 1/1 | 1/1 | 2200 | Fast; added imports + annotations beyond scope |
| gemini_free | 1/1 | 1/1 | 2500 | Good |
| cloudflare | 1/1 | 1/1 | 7100 | Good |
| kiro_cli | 1/1 | 1/1 | 10900 | Good |
| github_copilot_cli | 1/1 | 1/1 | 13300 | Good |
| grok_cli | 1/1 | 1/1 | 24600 | Slow |
| local_ollama | 0/1 | — | timeout | GPU contention |

---

## 2026-12-09 — Smoke bench, Groq + Gemini (3× repeats)

**Command:** `fw bench --smoke --providers groq,gemini_free --repeats 3`

| Case | Provider | OK/N | PASS | MS mean±rng | PREC/REC |
|---|---|---|---|---|---|
| s1_docstrings | groq | 3/3 | 3/3 | 3155±1055 | — |
| s1_docstrings | gemini_free | 3/3 | 3/3 | 2340±548 | — |
| s2_rename | groq | 3/3 | 3/3 | 1750±630 | — |
| s2_rename | gemini_free | 3/3 | 3/3 | 1960±472 | — |
| s3_seeded_review | groq | 3/3 | 3/3 | 53590±51797 | 1.00/0.75 |
| s3_seeded_review | gemini_free | 3/3 | 3/3 | 1935±574 | **1.00/1.00** |
| s3_type_hints | groq | 3/3 | 2/3 | — | — |
| s3_type_hints | gemini_free | 3/3 | 3/3 | 2890±703 | — |
| s4_extract_facts | groq | 3/3 | 3/3 | 2410±876 | 0.34/0.60 |
| s4_extract_facts | gemini_free | 3/3 | 3/3 | 1920±512 | **0.89/0.87** |

**Key findings:**
- Gemini is consistently faster and more accurate than Groq on review and extract_facts.
- Groq `s3_seeded_review` latency variance is extreme (±51 s) — not suitable for review tasks.
- Groq `s3_type_hints` has 1 fail per 3 runs — still truncating 203-line file even with retry.
- Gemini `s4_extract_facts` precision/recall (0.89/0.87) dramatically better than Groq (0.34/0.60).

**Routing confirmed correct:** `review` and `extract_facts` routes already exclude Groq.

---

## 2026-12-09 — Smoke bench, Cloudflare (3× repeats)

**Command:** `fw bench --smoke --providers cloudflare --repeats 3`

| Case | Provider | OK/N | PASS | MS mean±rng | PREC/REC |
|---|---|---|---|---|---|
| s1_docstrings | cloudflare | 3/3 | 3/3 | 8985±5100 | — |
| s2_rename | cloudflare | 3/3 | 3/3 | 3085±1319 | — |
| s3_seeded_review | cloudflare | 3/3 | 3/3 | 7901±9478 | **1.00/0.75** |
| s3_type_hints | cloudflare | 3/3 | 3/3 | 4196±647 | — |
| s4_extract_facts | cloudflare | 3/3 | 3/3 | 6838±8646 | 0.50/0.60 |

**Key findings:**
- Cloudflare passes all smoke tests reliably.
- `s3_seeded_review`: precision 1.00, recall 0.75 (consistently misses 1 bug — the min/max swap).
- `s4_extract_facts`: precision 0.50 — Cloudflare adds hallucinated facts for extract_facts tasks.
- Latency variance on `s3_seeded_review` and `s4_extract_facts` is high (8–9 s range).

**FW-8 ensemble implication:** Gemini + Cloudflare union on review tasks gives recall 1.00 at precision 1.00 (both have no false positives). The bug Cloudflare misses (min/max), Gemini catches.

---

## 2026-12-09 — fw batch docstrings, fw/*.py

**Command:** `fw batch docstrings --glob 'fw/*.py' --conventions 'Google-style docstrings, one-line summary only for simple functions'`

| File | Provider | AST | Notes |
|---|---|---|---|
| api_client.py | gemini_free | verified | — |
| batch.py | gemini_free | verified | — |
| bench.py | gemini_free | verified | — |
| cli.py | gemini_free | verified | — |
| config.py | gemini_free | verified | — |
| health.py | gemini_free | verified | — |
| quota.py | gemini_free | verified | — |
| report.py | gemini_free | verified | — |
| runner.py | gemini_free | verified | — |
| verify.py | gemini_free | verified | — |

**Result:** 10/10 ok, all AST-verified. One truncation retry (runner.py — large file, doubled max_tokens).  
**Manifest:** `state/batch/20261209T090958_docstrings.json`

---

## Ensemble data (from above)

Ensemble of Gemini + Cloudflare on `s3_seeded_review`:

| Metric | Gemini | Cloudflare | Ensemble (union) |
|---|---|---|---|
| Precision | 1.00 | 1.00 | 1.00 |
| Recall | 1.00 | 0.75 | 1.00 |
| Bugs found | 4/4 | 3/4 | 4/4 |

Union recall = max of both (since both have precision 1.00, no hallucinations). Ensemble is worthwhile when one provider consistently misses a finding the other catches.
