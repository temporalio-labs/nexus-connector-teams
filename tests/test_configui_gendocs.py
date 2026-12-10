"""Unit tests for configui/gendocs.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from nexus_connector_teams.configui.gendocs import main
from nexus_connector_teams.settings import END_MARKER, START_MARKER


def _doc_with_markers(content: str = "old table") -> str:
    return f"# Title\n\n{START_MARKER}\n{content}\n{END_MARKER}\n\nFooter\n"


def test_gendocs_main_updates_file(tmp_path: Path) -> None:
    setup = tmp_path / "setup.md"
    setup.write_text(_doc_with_markers("old table"))
    main(["--file", str(setup)])
    result = setup.read_text()
    assert START_MARKER in result
    assert END_MARKER in result
    # generated content replaced what was between the markers
    assert "old table" not in result


def test_gendocs_main_nonexistent_file_exits(tmp_path: Path) -> None:
    missing = tmp_path / "no-such-file.md"
    with pytest.raises(SystemExit) as exc:
        main(["--file", str(missing)])
    assert str(missing) in str(exc.value)


def test_gendocs_main_file_without_markers_exits(tmp_path: Path) -> None:
    setup = tmp_path / "setup.md"
    setup.write_text("# No markers here\n")
    with pytest.raises(SystemExit) as exc:
        main(["--file", str(setup)])
    assert str(setup) in str(exc.value)
