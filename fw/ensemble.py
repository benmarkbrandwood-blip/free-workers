"""
FW-8: Ensemble merge for review/audit tasks.

Usage:
    results = run_council(task, providers, tracker)
    merged = merge_findings(results)

Merge logic: group findings by whitespace-normalised quote; keep one entry per
group, adding agreed_by: [provider1, provider2, ...] showing which providers
flagged it. Sort by agreement count descending so the most-agreed findings
appear first.

Gate: only use --ensemble for review/audit_checklist/extract_facts tasks.
Never auto-apply ensemble output; always fw review first.
"""

from __future__ import annotations

import re
from typing import Any

_WS = re.compile(r"\s+")


def merge_findings(
    results: list,  # list[RunResult]
    min_agreement: int = 1,
) -> list[dict[str, Any]]:
    """
    Merge JSON findings across multiple provider runs.

    Groups findings by whitespace-normalised quote. Each group becomes one
    merged finding with agreed_by=[provider, ...] from all providers that
    reported it.

    Args:
        results: list of RunResult from run_council().
        min_agreement: only keep findings agreed by at least this many providers.
                       Default 1 = keep everything (union). Pass 2 for stricter.

    Returns:
        Merged list of finding dicts, sorted by agreement count descending.
    """
    # Groups keyed by normalised quote text; value = merged finding dict.
    groups: dict[str, dict[str, Any]] = {}

    for result in results:
        if result.status != "ok" or not result.output:
            continue
        provider = result.provider or "unknown"
        findings = _extract_findings(result.output)
        for finding in findings:
            norm_key = _normalise(finding.get("quote", ""))
            if norm_key not in groups:
                groups[norm_key] = {
                    **finding,
                    "agreed_by": [],
                }
            groups[norm_key]["agreed_by"].append(provider)

    merged = [
        f for f in groups.values()
        if len(f["agreed_by"]) >= min_agreement
    ]
    return sorted(merged, key=lambda f: len(f["agreed_by"]), reverse=True)


def ensemble_summary(merged: list[dict], providers: list[str]) -> str:
    """Return a human-readable summary of an ensemble merge."""
    n_all = len(merged)
    n_consensus = sum(1 for f in merged if len(f["agreed_by"]) == len(providers))
    n_sole = sum(1 for f in merged if len(f["agreed_by"]) == 1)
    lines = [
        f"Ensemble: {n_all} finding(s) across {len(providers)} provider(s)",
        f"  consensus (all agree): {n_consensus}",
        f"  sole provider:         {n_sole}",
        f"  partial agreement:     {n_all - n_consensus - n_sole}",
        "",
    ]
    for f in merged:
        agreed = ", ".join(f["agreed_by"])
        severity = f.get("severity", "")
        quote = (f.get("quote") or "")[:60]
        summary_text = (f.get("summary") or f.get("finding") or "")[:70]
        lines.append(f"  [{agreed}]  {severity}  {summary_text}")
        if quote:
            lines.append(f"    quote: {quote!r}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalise(text: str) -> str:
    return _WS.sub(" ", text).strip().lower()


def _extract_findings(output: str) -> list[dict]:
    """Extract a list of finding dicts from JSON output or plain text."""
    import json

    # Try to parse the whole string as JSON.
    try:
        parsed = json.loads(output)
        if isinstance(parsed, list):
            return [f for f in parsed if isinstance(f, dict)]
        if isinstance(parsed, dict) and "findings" in parsed:
            findings = parsed["findings"]
            if isinstance(findings, list):
                return [f for f in findings if isinstance(f, dict)]
    except (json.JSONDecodeError, ValueError):
        pass

    # Try to find a JSON array inside the text.
    start = output.find("[")
    end = output.rfind("]")
    if start != -1 and end > start:
        try:
            parsed = json.loads(output[start:end + 1])
            if isinstance(parsed, list):
                return [f for f in parsed if isinstance(f, dict)]
        except (json.JSONDecodeError, ValueError):
            pass

    return []
