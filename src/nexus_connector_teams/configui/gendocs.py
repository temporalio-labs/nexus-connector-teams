"""Writes the table of environment variables in docs/setup.md, between the settings START_MARKER
and END_MARKER lines, from the programs' settings lists. Run it from the repository root, through
`make docs`, after changing a variable; tests/test_docs.py fails while docs/setup.md is out of date.

    uv run python -m nexus_connector_teams.configui.gendocs --file docs/setup.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..config import PROGRAM
from ..settings import markdown, replace_generated

PROGRAMS = [PROGRAM]
"""The programs whose variables the docs list, in order."""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m nexus_connector_teams.configui.gendocs", description=__doc__)
    parser.add_argument("--file", default="docs/setup.md", help="the Markdown file to update")
    args = parser.parse_args(argv)
    path = Path(args.file)
    try:
        updated = replace_generated(path.read_text(), markdown(*PROGRAMS))
    except (OSError, ValueError) as e:
        sys.exit(f"{path}: {e}")
    path.write_text(updated)


if __name__ == "__main__":
    main()
