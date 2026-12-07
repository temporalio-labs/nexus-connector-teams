"""docs/setup.md's table of variables must match the settings list: run `make docs`."""

from __future__ import annotations

from pathlib import Path

from nexus_connector_teams.configui.gendocs import PROGRAMS
from nexus_connector_teams.settings import markdown
from nexus_connector_teams.settings.docs import current_generated

SETUP_MD = Path(__file__).resolve().parent.parent / "docs" / "setup.md"


def test_docs_up_to_date() -> None:
    assert current_generated(SETUP_MD.read_text()) == markdown(*PROGRAMS), "docs/setup.md is out of date: run make docs"
