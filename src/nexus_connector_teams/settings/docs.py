"""Markdown tables of a program's variables, for docs/setup.md."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import Program, Variable

# The generated tables go between these lines of a Markdown file; `replace_generated` replaces what
# is between them and keeps the rest.
START_MARKER = "<!-- settings:start -->"
END_MARKER = "<!-- settings:end -->"


def markdown(*programs: Program) -> str:
    """For each section, a heading and a table of its variables and families' members, with each
    family's help above the table. With more than one program, each program's sections follow a
    line naming it."""
    out: list[str] = []
    for p in programs:
        if len(programs) > 1:
            out.append(f"**{p.name}** (`{p.command}`):\n\n")
        for s in p.sections:
            out.append(f"### {s.title}\n\n")
            for f in s.families:
                out.append(f"{_with_docs(f.help, f.docs)}\n\n")
            out.append("| Variable | Required | Default | Meaning |\n|---|---|---|---|\n")
            for v in s.variables:
                out.append(_row(v.name, v.secret, v.required, v.default, _with_docs(_external(v) + v.help, v.docs)))
            for f in s.families:
                for m in f.members:
                    out.append(_row(f.name("<NAME>", m), m.secret, m.required, "", m.help))
            out.append("\n")
    return "".join(out)


def _row(name: str, secret: bool, required: str, default: str, help: str) -> str:
    name = f"`{name}` (secret)" if secret else f"`{name}`"
    return f"| {name} | {_cell(required)} | {_cell(default)} | {_cell(help)} |\n"


def _cell(s: str) -> str:
    """s made to fit in one table cell."""
    return s.replace("\n", " ").replace("|", "\\|")


def _external(v: Variable) -> str:
    """For an external variable, what reads it and under which other names."""
    if not v.external:
        return ""
    s = f"*Read by {v.external} from the process's environment"
    names = "`" + "`, `".join(v.aliases) + "`"
    if v.aliases and v.aliases_first:
        s += f"; first as {names}, which wins when set, even empty"
    elif v.aliases:
        s += f"; also as {names} when unset or empty"
    return s + ".* "


def _with_docs(help: str, docs: str) -> str:
    return f"{help} {docs}" if docs else help


def replace_generated(doc: str, generated: str) -> str:
    """doc with what is between START_MARKER and END_MARKER replaced by generated. Raises
    ValueError if either marker is missing."""
    before, sep, rest = doc.partition(START_MARKER + "\n")
    if not sep:
        raise ValueError(f"no {START_MARKER} line")
    _, sep, after = rest.partition(END_MARKER)
    if not sep:
        raise ValueError(f"no {END_MARKER} after {START_MARKER}")
    return before + START_MARKER + "\n" + generated + END_MARKER + after


def current_generated(doc: str) -> str:
    """What is between START_MARKER and END_MARKER in doc. Raises ValueError if either is missing."""
    _, sep, rest = doc.partition(START_MARKER + "\n")
    if not sep:
        raise ValueError(f"no {START_MARKER} line")
    current, sep, _ = rest.partition(END_MARKER)
    if not sep:
        raise ValueError(f"no {END_MARKER} after {START_MARKER}")
    return current
