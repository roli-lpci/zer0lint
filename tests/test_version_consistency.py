"""Every file that states the release version must state the same one."""

import re
from pathlib import Path

import pytest

from zer0lint import __version__

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "name, pattern",
    [
        ("pyproject.toml", r'^version = "([^"]+)"'),
        ("CITATION.cff", r"^version: (\S+)"),
        (".zenodo.json", r'"version": "([^"]+)"'),
        ("codemeta.json", r'"version": "([^"]+)"'),
        ("codemeta.json", r"pypi\.org/project/zer0lint/([^/]+)/"),
        ("CHANGELOG.md", r"^## \[?(\d[^\]\s]*)"),
        ("README.md", r"^zer0lint v(\S+) "),
    ],
)
def test_stated_version_matches_package(name, pattern):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert re.search(pattern, text, re.MULTILINE).group(1) == __version__
