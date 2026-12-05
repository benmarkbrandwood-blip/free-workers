# Pre-send secret scan: Python regex patterns for validate.py (checked 5 Dec 2026)

Scope: pure-regex scan of a free-form prompt before it is sent to an external AI provider. The aim is to catch common accidental secrets, not to be an exhaustive scanner. The patterns are based on the gitleaks and detect-secrets rule sets, the GitHub and AWS documentation, and RFC 6750. They were run against a small set of positive and negative samples, not against real corpora.

## Recommendation on a library

Hand-roll the patterns and borrow them from gitleaks and detect-secrets. The detect-secrets README documents a command-line `--string` option and file scanning, but no Python function for scanning a string ([detect-secrets README](https://raw.githubusercontent.com/Yelp/detect-secrets/master/README.md), accessed 5 Dec 2026). It also says it is "not meant to be a sure-fire solution" and misses multi-line secrets. I found no maintenance status in the README and did not check its changelog. A dozen compiled regexes avoid a dependency and fit a pure-regex design. If you want a cross-check, run detect-secrets in the test suite only.

## Patterns

Compile them all with `re.compile` once at import time.

### (1) Generic prefixed API keys

```python
# Generic prefix + 20 or more key characters. High false-positive risk; see notes.
GENERIC_PREFIXED_KEY = r"\b(?:sk|ak|pk|rk)[-_][A-Za-z0-9][A-Za-z0-9_-]{19,}"

# Vendor-specific, low false-positive risk
ANTHROPIC_KEY = r"\bsk-ant-(?:api03|admin01)-[A-Za-z0-9_\-]{93}AA"
OPENAI_LEGACY_KEY = r"\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}"
```

- Source: nothing authoritative exists for a generic `sk-/ak-` pattern, so that line is my own. The Anthropic pattern is gitleaks rules `anthropic-api-key` and `anthropic-admin-api-key` ([gitleaks.toml](https://raw.githubusercontent.com/gitleaks/gitleaks/master/config/gitleaks.toml), accessed 5 Dec 2026). The legacy OpenAI pattern is from [detect-secrets' OpenAI plugin](https://raw.githubusercontent.com/Yelp/detect-secrets/master/detect_secrets/plugins/openai.py) and the last alternative of gitleaks `openai-api-key`.
- Gap: gitleaks' `sk-proj-`, `sk-svcacct-` and `sk-admin-` forms are not covered by `OPENAI_LEGACY_KEY`, though the generic line will usually catch them.
- Known false positives: the generic line matches any hyphenated slug starting with `sk-`, `ak-`, `pk-` or `rk-` that is 20 or more characters. The `\b` stops matches inside words such as `task-` or `ask-`. gitleaks' `generic-api-key` rule is keyword-and-assignment based and far looser. Do not use it for a refuse-to-send gate.

### (2) AWS access key IDs

```python
AWS_ACCESS_KEY_ID = r"\b(?:A3T[A-Z0-9]|AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16}\b"
```

- Source: this is gitleaks `aws-access-token`. detect-secrets uses the same prefixes with `[0-9A-Z]{16}` and no word boundaries ([aws.py](https://raw.githubusercontent.com/Yelp/detect-secrets/master/detect_secrets/plugins/aws.py)). AWS documents the prefixes: AKIA is a long-term access key, ASIA is a temporary STS key, ABIA is an STS service bearer token and ACCA is a context-specific credential ([AWS IAM identifiers](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_identifiers.html), accessed 5 Dec 2026). The AWS page gives no character length. The 20-character total comes only from the two tools.
- Known false positives: the AWS documentation example `AKIAIOSFODNN7EXAMPLE` matches, which is acceptable for a refuse-to-send gate. The base32 restriction `[A-Z2-7]` makes random uppercase strings unlikely to match. A secret access key (40 characters) has no prefix and is not detected.

### (3) PEM private key headers

```python
PRIVATE_KEY_HEADER = r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----|PuTTY-User-Key-File-\d"
```

- Source: this is my header-only simplification of gitleaks `private-key`, which also requires 64 or more following characters up to a closing marker. detect-secrets matches a fixed list of headers: DSA, EC, OPENSSH, PGP (`PRIVATE KEY BLOCK`), plain, RSA, SSH2 ENCRYPTED, and `PuTTY-User-Key-File-2` ([private_key.py](https://raw.githubusercontent.com/Yelp/detect-secrets/master/detect_secrets/plugins/private_key.py)). In testing it matched the RSA, plain, OPENSSH, PGP and ENCRYPTED headers, and did not match `BEGIN CERTIFICATE` or `BEGIN PUBLIC KEY`. RFC 7468 (the PEM specification) was not fetched, so it is not cited.
- Known false positives: header-only matching fires on documentation that merely mentions the header. This is deliberate, so that a truncated or partially pasted key still blocks.

### (4) GitHub tokens

```python
GITHUB_CLASSIC_AND_APP = r"\bgh[pousr]_[A-Za-z0-9_]{36,}"
GITHUB_APP_INSTALL_NEW = r"\bghs_[A-Za-z0-9_.\-]{36,}"   # new stateless format
GITHUB_FINE_GRAINED = r"\bgithub_pat_[A-Za-z0-9_]{22,}"
```

- Source: the prefixes are documented: `ghp_` classic PAT, `github_pat_` fine-grained PAT, `gho_` OAuth, `ghu_` and `ghs_` GitHub App, and `ghr_` refresh ([GitHub docs](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/about-authentication-to-github), accessed 5 Dec 2026). The lengths come from the tools. gitleaks uses `ghp_[0-9a-zA-Z]{36}` and `github_pat_\w{82}`. detect-secrets uses `(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36}`.
- Important change: since 27 April 2026, GitHub has been rolling out a stateless `ghs_APPID_JWT` format for new installation tokens. GitHub warns that code expecting exactly 40 characters may break ([GitHub docs](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/about-authentication-to-github)). Fixed-length patterns from gitleaks and detect-secrets may therefore miss these, which is why `{36,}` and the extra `ghs_` line are used. The `ghs_` pattern is my inference from the `APPID_JWT` description, not a published regex.
- Deviation from the tools: `github_pat_` is relaxed to 22 or more characters (the tools use 82), trading some precision for catching truncated pastes.
- Known false positives: very low. The [GitHub engineering blog](https://github.blog/engineering/platform-security/behind-githubs-new-authentication-token-formats/) says the CRC32 checksum in the last 6 characters "virtually eliminates false positives for secret scanning offline". Validating it is optional and more code than a pre-send gate needs.

### (5) Bearer tokens in HTTP header format

```python
BEARER_TOKEN = r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]{20,}=*"
```

- Source: RFC 6750 defines `credentials = "Bearer" 1*SP b64token`, where `b64token` is letters, digits and `- . _ ~ + /` followed by `=` padding ([RFC 6750](https://www.rfc-editor.org/rfc/rfc6750), accessed 5 Dec 2026). The 20-character minimum and the `(?i)` flag are my choices and are not from the RFC. The HTTP specification was not fetched, so there is no citation for case-insensitivity of the scheme name.
- Known false positives: `Bearer authentication-scheme-documentation` matches, and so would any long hyphenated word after "bearer". Plain prose such as "the bearer of this news" does not match. To cut false positives, require an `Authorization:` prefix, at the cost of missing bare tokens.

## Usage sketch

```python
import re
SECRET_PATTERNS = {name: re.compile(p) for name, p in {
    "generic_prefixed_key": GENERIC_PREFIXED_KEY,
    "anthropic_key": ANTHROPIC_KEY,
    "openai_legacy_key": OPENAI_LEGACY_KEY,
    "aws_access_key_id": AWS_ACCESS_KEY_ID,
    "private_key_header": PRIVATE_KEY_HEADER,
    "github_token": GITHUB_CLASSIC_AND_APP,
    "github_app_token_new": GITHUB_APP_INSTALL_NEW,
    "github_fine_grained": GITHUB_FINE_GRAINED,
    "bearer_token": BEARER_TOKEN,
}.items()}

def find_secrets(text: str) -> list[str]:
    return [name for name, rx in SECRET_PATTERNS.items() if rx.search(text)]
```

Report only the rule name, never the matched text, so the refusal message does not leak the secret into logs.

## What this does not cover

- Nothing authoritative was found for the generic `sk-`/`ak-` pattern or for the bearer length threshold.
- Current key formats for other vendors (Google, Slack, Stripe and others) were not verified. Add rules from the gitleaks file if your providers use other prefixes.
- The patterns were not tested against real prompts. Run them over a few recent prompts to measure the false-positive rate before enabling the refusal.
