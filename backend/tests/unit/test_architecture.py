"""UT-ARCH-01: the pure pipeline package never imports the web app."""

import re
from pathlib import Path

PKG = Path(__file__).resolve().parents[2] / "dancecoach"


def test_dancecoach_does_not_import_app():
    bad = [p for p in PKG.rglob("*.py")
           if re.search(r"^\s*(from|import)\s+app(\.|\s|$)", p.read_text(), re.M)]
    assert bad == []


def test_private_folder_gitignored():
    gi = (PKG.parents[1] / ".gitignore").read_text()
    for entry in ["private/", ".venv/", "node_modules/", "*.db", "data/", ".env", "__pycache__/"]:
        assert entry in gi
