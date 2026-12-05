"""Task prompt templates and response code extraction."""

from __future__ import annotations

import re

_SYSTEM = (
    "You are a code assistant. Output only a single fenced code block "
    "containing the complete modified file. Do not explain. "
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
        "Summarise the following text in under {max_words} words. "
        "Return the summary as plain text (no code block)."
    ),
    "tests_draft": (
        "Draft pytest unit tests for the following code, based on the stated "
        "behaviour. Output only the test file."
    ),
    "alternatives": (
        "Give three alternative implementations or names for: {description}. "
        "Number them 1, 2, 3. No code block needed."
    ),
}

_CODE_BLOCK = re.compile(r"```(?:[a-zA-Z0-9_+.-]*)?\n(.*?)```", re.DOTALL)


def build_messages(task: dict, file_content: str) -> list[dict]:
    """Return a messages list ready for ApiClient.chat()."""
    task_type = task.get("task", "docstrings")
    template = _TASK_INSTRUCTIONS.get(task_type, task.get("instructions", ""))

    try:
        instruction = template.format(**task)
    except (KeyError, ValueError):
        instruction = template

    custom = task.get("instructions", "")
    if custom and custom != instruction:
        instruction = f"{instruction}\n\n{custom}"

    user_content = instruction
    if file_content:
        user_content += f"\n\n```\n{file_content}\n```"

    return [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": user_content},
    ]


def extract_code(response: str) -> str | None:
    """Return the content of the first fenced code block, or None."""
    m = _CODE_BLOCK.search(response)
    return m.group(1) if m else None
