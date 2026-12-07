"""scan_logs.py — scan a directory of log files for error patterns."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ERROR_RE = re.compile(r"\b(ERROR|CRITICAL)\b", re.IGNORECASE)
WARNING_RE = re.compile(r"\bWARN(ING)?\b", re.IGNORECASE)


def scan_file(path: Path, errors_only: bool) -> list[str]:
    hits = []
    for lineno, line in enumerate(path.read_text().splitlines(), 1):
        if ERROR_RE.search(line) or (not errors_only and WARNING_RE.search(line)):
            hits.append(f"{path.name}:{lineno!s}: {line.rstrip()}")
    return hits


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan log files for errors/warnings.")
    parser.add_argument("directory", help="Directory containing .log files.")
    parser.add_argument(
        "--errors-only",
        action="store_true",
        help="Report only ERROR/CRITICAL lines (skip warnings).",
    )
    args = parser.parse_args()

    logs = sorted(Path(args.directory).glob("*.log"))
    if not logs:
        print("No .log files found.")
        return

    all_hits: list[str] = []
    for log in logs:
        all_hits.extend(scan_file(log, args.errors_only))

    for hit in all_hits:
        print(hit)

    print(f"\nTotal: {len(all_hits)} match(es) in {len(logs)} file(s).")


if __name__ == "__main__":
    main()
