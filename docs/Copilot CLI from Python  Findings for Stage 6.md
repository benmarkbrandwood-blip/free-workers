# Copilot CLI from Python: findings for Stage 6

Checked: 5 December 2026 (AEDT). All sources accessed on that date. Official GitHub documentation is preferred; third-party pages are labelled where used.

## Bottom line

- **The `gh-copilot` extension is dead, so there is no minimum gh version to satisfy.** It stopped working on 25 October 2025. The `gh copilot suggest` and `gh copilot explain` commands no longer exist.
- **Use the standalone `copilot` binary.** `gh copilot` now runs it, from gh v2.86.0 onward (21 January 2026). For a Python subprocess it is safer to install and call `copilot` directly.
- **There is no `--yes` flag.** Non-interactive mode is `-p`, and approval is handled by explicit allow and deny flags.
- **Copilot Free can run it, but the quota is unknown.** The "about 50 premium requests a month" assumption is out of date. Since 1 June 2026 usage is metered in AI credits, and GitHub publishes no credit number for Free.
- **Verdict: Stage 6 is feasible but should be a small, measured probe.** The interface is solid. The unknown is how many calls Free allows.

## (a) Minimum gh version and Ubuntu upgrade path

### Version

- The old extension was deprecated on 25 October 2025 and the repository is archived. The README tells users to migrate to GitHub Copilot CLI ([github/gh-copilot](https://github.com/github/gh-copilot), accessed 5 Dec 2026).
- The extension README states no minimum gh version, and since the extension is dead the question no longer matters.
- **gh v2.86.0 (21 January 2026):** "`gh copilot` will prompt to install, then run Copilot CLI" and "`gh copilot <args>` will execute the Copilot CLI, forwarding any arguments and flags" ([gh v2.86.0 release notes](https://github.com/cli/cli/releases/tag/v2.86.0), accessed 5 Dec 2026).
- The gh manual calls this wrapper "currently in preview and subject to change". If Copilot CLI isn't installed, gh downloads it into `~/.local/share/gh/copilot`. Flags for Copilot must come after `--`, as in `gh copilot -- --help` ([gh copilot manual](https://cli.github.com/manual/gh_copilot), accessed 5 Dec 2026).
- **Not documented:** The manual doesn't say how the wrapper behaves without a terminal, so whether the install prompt would hang a subprocess is unconfirmed.
- **Recommendation:** Treat v2.86.0 as the floor if you use the wrapper. You don't need gh at all if you install `copilot` yourself.

### Upgrading gh on Ubuntu 22.04

- Your 2.4.0 is the 2022 Ubuntu package. The gh maintainers say "strongly recommend official Debian packages" over the Ubuntu community package. They note the community 2.45.x and 2.46.x builds are "broken due to deprecated GitHub APIs" ([cli/cli install_linux.md](https://github.com/cli/cli/blob/trunk/docs/install_linux.md), accessed 5 Dec 2026).
- Official install, taken from that file:

```bash
(type -p wget >/dev/null || (sudo apt update && sudo apt install wget -y)) \
&& sudo mkdir -p -m 755 /etc/apt/keyrings \
&& out=$(mktemp) && wget -nv -O$out https://cli.github.com/packages/githubcli-archive-keyring.gpg \
&& cat $out | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg > /dev/null \
&& sudo chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
&& sudo mkdir -p -m 755 /etc/apt/sources.list.d \
&& echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list > /dev/null \
&& sudo apt update \
&& sudo apt install gh -y
gh --version
```

- Upgrade later with `sudo apt update && sudo apt install gh`.
- **Recent change:** The gh site announces a PGP signing key rotation for Linux packages, effective 5 September 2026, with "workarounds and fixes for installation and update problems" ([GitHub CLI site](https://cli.github.com/), accessed 5 Dec 2026). The install page I fetched doesn't explain the rotation. If `apt update` reports a signature error, re-download the keyring file with the command above.
- **Ubuntu 22.04:** I found no source saying it is unsupported by the official repository.

## (b) Documented non-interactive interface

### Flags

Current flags for scripts ([Copilot CLI programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference), accessed 5 Dec 2026):

| Need | Flag | Documented behaviour |
|---|---|---|
| Run one prompt and exit | `-p PROMPT` / `--prompt` | Runs non-interactively, exits "with a nonzero status if the run is interrupted or the model returns a completely empty final response". `@path` in the prompt includes a file as context |
| Plain text only | `-s` | "Suppress stats and decoration, outputting only the agent's response. Ideal for piping output in scripts" |
| No questions from the agent | `--no-ask-user` | "Prevent the agent from pausing to seek additional user input" |
| Machine-readable output | `--output-format json` | JSONL, one object per line. Default is `text` |
| No self-update mid-run | `--no-auto-update` | Stops automatic updates and a newer cached version running instead |
| Extra folders | `--add-dir` | Adds an allowed path |
| Allow or block tools | `--allow-tool`, `--deny-tool` | Comma-separated lists |
| Bypass all approval | `--allow-all-tools`, `--allow-all` / `--yolo` | Blanket permissions. Avoid |
| Middle ground | `--assisted-approval` | Non-interactive only. A safety review approves eligible requests and the rest are denied |

### The `--yes` question

- **No `--yes` flag exists.** The closest equivalents are `--allow-all-tools` and `--allow-all` (alias `--yolo`).
- **If you pass no permission flags, approvals are denied.** The docs say: "Without any permission options, requests that need approval are denied, and Copilot often can't finish the task".
- **Answer-only use needs no approval.** Pure question-and-answer prompts need no tools, so no confirmation arises and nothing hangs.
- **Fully non-interactive means no terminal.** Since approvals can't be answered, `-p` runs don't wait on a prompt ([programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference), accessed 5 Dec 2026).

### Authentication

- Environment variables in precedence order: `COPILOT_GITHUB_TOKEN`, then `GH_TOKEN`, then `GITHUB_TOKEN` ([programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference), accessed 5 Dec 2026).
- The token can be a fine-grained personal access token with the "Copilot Requests" permission, created on your personal account ([install docs](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli), accessed 5 Dec 2026).
- Or run `copilot`, then `/login`, once interactively. The `/login` route is simpler on a personal machine.

### Install without gh

- `curl -fsSL https://gh.io/copilot-install | bash`, or `npm install -g @github/copilot` (Node 22 or later) ([install docs](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli), accessed 5 Dec 2026).

### Subprocess command

```python
import subprocess

def copilot_ask(prompt: str, timeout: int = 180) -> str:
    cmd = [
        "copilot", "-p", prompt,
        "-s", "--no-ask-user", "--no-auto-update",
        "--deny-tool=shell,write",   # answer mode: no tools; verify tool names with `copilot --help`
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"copilot failed rc={r.returncode}: {r.stderr[-500:]}")
    return r.stdout.strip()
```

- No `--model`: Copilot Free offers "auto model selection only" ([plans](https://docs.github.com/en/copilot/get-started/plans), accessed 5 Dec 2026).
- `stdin=subprocess.DEVNULL` guards against waiting on input.
- **Unverified:** The docs example uses `--allow-tool='write, shell'`, so the tool names `shell` and `write` look right. Confirm the exact names locally before relying on `--deny-tool`.
- Via gh, the same call would be `["gh", "copilot", "--", "-p", prompt, "-s", ...]`.
- **Untested:** I haven't run any of this against a live account.

## (c) Copilot Free and quota

### Is programmatic use allowed?

- **Copilot CLI is available on all plans**, including Free ([About Copilot CLI](https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli), accessed 5 Dec 2026; [Plans](https://docs.github.com/en/copilot/get-started/plans), accessed 5 Dec 2026).
- **Programmatic mode is documented:** "To use the CLI programmatically, include the `-p` or `--prompt` command-line option" ([About Copilot CLI](https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli), accessed 5 Dec 2026).
- **Not found:** I found no Free-specific ban or permission for automated use, and no ToS page tying `-p` to a plan. This is documented as supported, not explicitly licensed for Free.
- Copilot Free is only for individuals without Copilot through an organisation or enterprise ([Plans](https://docs.github.com/en/copilot/get-started/plans), accessed 5 Dec 2026). Your wife's account qualifies only if she has no university or employer seat.

### Quota: conflicting sources

| Claim | Source | Date | Status |
|---|---|---|---|
| Free gets "50 premium requests per month" | Old setup doc, Japanese version of the GitHub Docs page ([GitHub Docs](https://docs.github.com/ja/copilot/get-started/setting-up-github-copilot/setting-up-github-copilot-for-yourself), accessed 5 Dec 2026), and a third-party summary ([agentpatterns.ai](https://agentpatterns.ai/training/copilot/surface-map/), accessed 5 Dec 2026) | Page dated May 2026, before the billing change | **Outdated** |
| Free has "an allowance of GitHub AI Credits" with no number given; 2,000 code completions a month | Usage-based billing for individuals ([GitHub Docs](https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/billing), accessed 5 Dec 2026) | Page dated 25 Nov 2026 | **Current** |

- **Which is more recent:** The AI-credits wording. Usage-based billing went live on 1 June 2026, replacing premium requests with GitHub AI Credits ([GitHub blog, 27 Apr 2026](https://github.blog/news-insights/company-news/github-copilot-is-moving-to-usage-based-billing/); [changelog, 1 Jun 2026](https://github.blog/changelog/2026-06-01-updates-to-github-copilot-billing-and-plans/), accessed 5 Dec 2026).
- **How credits work:** 1 AI credit equals $0.01, cost depends on the model and token count, and CLI usage is billed this way. Allowances reset at 00:00 UTC on the first of each month ([billing docs](https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/billing), accessed 5 Dec 2026).
- **Published numbers:** The docs table lists base credits only for Pro (1,000), Pro+ (3,900) and Max (10,000). **No figure for Free is published** ([billing docs](https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/billing), accessed 5 Dec 2026).
- **Nothing current found** for a premium-request count on Free.
- **Not documented:** The billing page doesn't say whether `-p` runs cost the same as interactive ones. It also doesn't say what Free does at zero credits. For paid plans, exhausted credits mean upgrade, pay extra, or wait until the next reset. A Free account with no payment method should stop, but that is not stated for Free.
- **Practical effect:** Measure it. Run a known small prompt a few times and watch the usage figure in your GitHub Copilot settings before counting on any number.

### Privacy

- Copilot Free uses your data for training unless you opt out ([GitHub Docs, manage policies](https://docs.github.com/en/copilot/how-tos/manage-your-account/manage-policies), accessed 5 Dec 2026, as found in earlier research). Keep this provider at the P1 level, and only after opting out.

## What this changes for Stage 6

1. Drop the `gh copilot suggest` and `gh copilot explain` design entirely.
2. Install the standalone `copilot` binary, and treat `gh` as optional.
3. Use answer mode only: `-p`, `-s`, `--no-ask-user`, `--no-auto-update`, with write and shell tools denied.
4. Set the provider's quota in `providers.toml` as `status = "unverified"` with a note that the allowance is unpublished. Start with a conservative daily cap, such as 5 calls, and raise it only after you've measured.
5. Gate the stage on a one-hour probe: five answer-mode calls, with clean text output, a nonzero exit code on failure, and a visible drop in the credit meter.
