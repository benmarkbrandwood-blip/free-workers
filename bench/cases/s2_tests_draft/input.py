"""Semver parsing utilities."""

from __future__ import annotations


def parse_semver(version: str) -> tuple[int, int, int]:
    parts = version.lstrip("v").split(".")
    if len(parts) != 3:
        raise ValueError(f"invalid semver: {version!r}")
    major, minor, patch = parts
    return int(major), int(minor), int(patch)


def is_newer(a: str, b: str) -> bool:
    return parse_semver(a) > parse_semver(b)


def next_patch(version: str) -> str:
    major, minor, patch = parse_semver(version)
    return f"{major}.{minor}.{patch + 1}"
