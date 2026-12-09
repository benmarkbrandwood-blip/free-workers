"""Task prompt templates and response code extraction."""

from __future__ import annotations

import json
import re

_SYSTEM = (
    "You are a code assistant. Output only a single fenced code block "
    "containing the complete modified file. Do not explain. "
    "If the request is unclear, output exactly: UNCLEAR"
)

_SYSTEM_TEXT = (
    "You are a helpful assistant. Output plain text only — no code blocks. "
    "If the request is unclear, output exactly: UNCLEAR"
)

_SYSTEM_JSON = (
    "You are a code assistant. Output only a single fenced JSON block. "
    "No explanation. If the request is unclear, output exactly: UNCLEAR"
)

_SYSTEM_ADVICE = (
    "You are a thoughtful, direct advisor. "
    "Give concrete, specific advice in plain prose — no bullet overload, no hedging preamble. "
    "If the request is unclear, output exactly: UNCLEAR"
)

_TASK_INSTRUCTIONS: dict[str, str] = {
    "docstrings": (
        "Add Google-style docstrings and type annotations to every function "
        "and class. Do not change logic or existing comments."
    ),
    "rename": (
        "Rename the symbol {from_name!r} to {to_name!r} everywhere in this "
        "file. Do not change anything else."
    ),
    "summarise": (
        "Summarise the following text in under 200 words. "
        "Return the summary as plain text (no code block)."
    ),
    "web_search": (
        "Search the web to answer the following question accurately and concisely. "
        "Report what you find: key facts, any caveats about freshness, and the source URL if available."
    ),
    "tests_draft": (
        "Draft pytest unit tests for the following code, based on the stated "
        "behaviour. Output only the test file."
    ),
    "alternatives": (
        "Give three alternative implementations or names for: {description}. "
        "Number them 1, 2, 3. No code block needed."
    ),
    "type_hints": (
        "Add type annotations to every function parameter and return value. "
        "Do not add or change docstrings, logic, or comments."
    ),
    "review": (
        "Review the following code for bugs, logic errors, and defects. "
        "Output a JSON array of findings. Each finding must have: "
        "\"line\" (int), \"severity\" (\"error\"|\"warning\"|\"info\"), "
        "\"message\" (string), \"quote\" (exact text from the code that is wrong). "
        "Only report genuine issues. If none, return []."
    ),
    "triage": (
        "Classify each item in the following tool output as "
        "\"real\", \"false_positive\", or \"unsure\". "
        "Output a JSON array: "
        "[{{\"id\": <int>, \"verdict\": \"real\"|\"false_positive\"|\"unsure\", \"reason\": \"...\"}}]. "
        "Items:\n{items}"
    ),
    "audit_checklist": (
        "Check the following content against each checklist item. "
        "Output a JSON array: "
        "[{{\"item\": \"...\", \"status\": \"pass\"|\"fail\"|\"unsure\", \"evidence\": \"exact quote or empty\"}}]. "
        "Checklist:\n{checklist}"
    ),
    "extract_facts": (
        "Extract all significant decisions, constraints, and open issues from the following document. "
        "For each finding output: "
        "\"type\" (\"decision\"|\"constraint\"|\"open_issue\"|\"fact\"), "
        "\"statement\" (brief description), "
        "\"quote\" (verbatim text from the source — must be an exact substring). "
        "Output a JSON array. If nothing found, return []."
    ),
    "claim_check": (
        "Check whether the following claim is supported, contradicted, or inconclusive "
        "given the content below. "
        "Output JSON: "
        "{{\"verdict\": \"supported\"|\"contradicted\"|\"inconclusive\", "
        "\"evidence\": \"exact quote from the content\", "
        "\"reason\": \"brief explanation\"}}. "
        "Claim: {claim}"
    ),
    "doc_sync": (
        "Update the section '{section}' in the document below to reflect the following changes:\n"
        "{changes}\n\n"
        "Output only the new section text — no heading, no surrounding document content."
    ),
    "gen_fixture": (
        "Write a self-contained Python script that generates a 5-second synthetic ECG signal "
        "at 500 Hz using numpy only (no scipy, no matplotlib, no other third-party imports). "
        "Requirements:\n"
        "1. Store the generated signal in a 1-D numpy array named `signal`.\n"
        "2. Include a threshold-based peak detector that estimates heart rate "
        "and stores the result in `heart_rate_bpm` (a float).\n"
        "3. Print `heart_rate_bpm` at the end.\n"
        "4. The script must run with: python <filename>\n"
        "Output only the Python script. No explanation."
    ),
    "advise": (
        "You are an expert advisor. Give concrete, actionable advice on the following topic or question. "
        "Identify the key considerations, tradeoffs, and your recommended course of action. "
        "Be direct and specific — no vague platitudes."
    ),
    "critique": (
        "You are a critical reviewer. Identify the weaknesses, risks, blind spots, and "
        "failure modes in the following idea, plan, or design. "
        "Be honest and specific. Prioritise the most serious issues."
    ),
    "devils_advocate": (
        "Play devil's advocate. Argue as strongly as possible AGAINST the following idea or position. "
        "Steelman the opposition, raise the strongest counterarguments, and highlight what the "
        "proposer may be overlooking or wishful-thinking about. "
        "Be forceful — this is an adversarial exercise."
    ),
    "log_summarise": (
        "Analyse the following bench-test log. Count and report:\n"
        "- Total PASS entries\n"
        "- Total FAIL entries\n"
        "- Anomalies (unexpected readings, timeouts, or out-of-range values)\n"
        "- Missing steps (expected test steps referenced in PASS/FAIL lines "
        "but with no prior log entry)\n"
        "Output JSON only: "
        "{{\"pass\": <int>, \"fail\": <int>, \"anomaly\": <int>, \"missing_step\": <int>}}."
    ),
}

_OUTPUT_KIND: dict[str, str] = {
    "docstrings": "code",
    "rename": "code",
    "tests_draft": "code",
    "type_hints": "code",
    "summarise": "text",
    "alternatives": "text",
    "review": "json",
    "triage": "json",
    "audit_checklist": "json",
    "extract_facts": "json",
    "claim_check": "json",
    "doc_sync": "text",
    "gen_fixture": "code",
    "log_summarise": "json",
    "web_search": "text",
    "advise": "advice",
    "critique": "advice",
    "devils_advocate": "advice",
}

_CODE_BLOCK = re.compile(r"```(?:[a-zA-Z0-9_+.-]*)?\n(.*?)```", re.DOTALL)
_JSON_BLOCK = re.compile(r"```(?:json)?\n(.*?)```", re.DOTALL)


def get_output_kind(task_type: str) -> str:
    """Return 'code', 'text', or 'json' for the given task type. Unknown types default to 'code'."""
    return _OUTPUT_KIND.get(task_type, "code")


def build_messages(task: dict, file_content: str) -> list[dict]:
    """Return a messages list ready for ApiClient.chat()."""
    task_type = task.get("task", "docstrings")
    output_kind = get_output_kind(task_type)
    template = _TASK_INSTRUCTIONS.get(task_type, task.get("instructions", ""))

    try:
        instruction = template.format(**task)
    except (KeyError, ValueError):
        instruction = template

    custom = task.get("instructions", "")
    if custom and custom != instruction:
        instruction = f"{instruction}\n\n{custom}"

    # Inject project-specific constraints/conventions (FW-11).
    # Keep this block short — only rules, not overviews.
    extras: list[str] = []
    if task.get("constraints"):
        extras.append(f"Constraints:\n{task['constraints']}")
    if task.get("conventions"):
        extras.append(f"Conventions:\n{task['conventions']}")
    if extras:
        instruction = "\n\n".join([instruction] + extras)

    user_content = instruction
    if file_content:
        line_count = file_content.count("\n") + 1
        user_content += f"\n\n```\n{file_content}\n```"
        if output_kind == "code" and line_count > 60:
            user_content += f"\n\n(The file above is {line_count} lines — output all of them.)"

    if output_kind == "advice":
        system = _SYSTEM_ADVICE
    elif output_kind == "text":
        system = _SYSTEM_TEXT
    elif output_kind == "json":
        system = _SYSTEM_JSON
    else:
        system = _SYSTEM

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user_content},
    ]


def extract_code(response: str) -> str | None:
    """Return the content of the first fenced code block, or None."""
    m = _CODE_BLOCK.search(response)
    return m.group(1) if m else None


def extract_json(response: str) -> list | dict | None:
    """Return parsed JSON from a fenced JSON block, or None."""
    m = _JSON_BLOCK.search(response)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # Try bare JSON (some models skip the fence)
    try:
        return json.loads(response.strip())
    except json.JSONDecodeError:
        return None
