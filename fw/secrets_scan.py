"""
Pre-send secret scanner.

Scans a prompt string for common accidentally-included secrets before it is
sent to any external provider. Reports only the rule name that matched —
never the matched text — so the refusal message cannot leak the secret.

Patterns sourced from gitleaks and detect-secrets (checked 2026-12-05).
See docs/Pre-send Secret Scan Regex Patterns.md for sources and caveats.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_PATTERNS: dict[str, str] = {
    # Generic prefixed key: sk-/ak-/pk-/rk- followed by 20+ chars.
    # High false-positive risk for sk- in particular; see research doc.
    "generic_prefixed_key": r"\b(?:sk|ak|pk|rk)[-_][A-Za-z0-9][A-Za-z0-9_-]{19,}",

    # Vendor-specific — low false-positive risk.
    "anthropic_key": r"\bsk-ant-(?:api03|admin01)-[A-Za-z0-9_\-]{93}AA",
    "openai_legacy_key": r"\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}",

    # AWS access key ID prefixes (AKIA, ASIA, ABIA, ACCA, A3T*).
    "aws_access_key_id": r"\b(?:A3T[A-Z0-9]|AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16}\b",

    # PEM private key headers (RSA, EC, OPENSSH, PGP, plain, etc.).
    # Header-only match is intentional: catches truncated/pasted keys too.
    "private_key_header": (
        r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"
        r"|PuTTY-User-Key-File-\d"
    ),

    # GitHub tokens — classic PAT, OAuth, App, refresh.
    "github_token": r"\bgh[pousr]_[A-Za-z0-9_]{36,}",
    # New stateless ghs_ format (rolling out from Apr 2026).
    "github_app_token_new": r"\bghs_[A-Za-z0-9_.\-]{36,}",
    # Fine-grained PAT.
    "github_fine_grained": r"\bgithub_pat_[A-Za-z0-9_]{22,}",

    # Bearer token in HTTP header format (RFC 6750).
    "bearer_token": r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]{20,}=*",
}

# Compile once at import time.
_COMPILED: dict[str, re.Pattern] = {
    name: re.compile(pattern) for name, pattern in _PATTERNS.items()
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def find_secrets(text: str) -> list[str]:
    """
    Return the names of every secret pattern that matches in text.
    Returns an empty list when the text is clean.
    Never returns the matched value — only the rule name.
    """
    return [name for name, rx in _COMPILED.items() if rx.search(text)]
