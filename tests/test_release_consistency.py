"""Tests that keep the release metadata in sync."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
MANIFEST = ROOT / "custom_components" / "yealink_t54w" / "manifest.json"
CHANGELOG = ROOT / "CHANGELOG.md"

_CHANGELOG_HEADING = re.compile(r"^##\s+(\S+)\s+–\s+\d{4}-\d{2}-\d{2}$", re.MULTILINE)


def test_manifest_version_matches_the_latest_changelog_entry() -> None:
    version = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
    match = _CHANGELOG_HEADING.search(CHANGELOG.read_text(encoding="utf-8"))

    assert match is not None, "CHANGELOG.md has no release heading"
    assert match.group(1) == version, (
        f"manifest version {version!r} differs from the newest CHANGELOG "
        f"entry {match.group(1)!r}"
    )


def test_changelog_has_no_duplicate_versions() -> None:
    versions = _CHANGELOG_HEADING.findall(CHANGELOG.read_text(encoding="utf-8"))
    assert len(versions) == len(set(versions))
