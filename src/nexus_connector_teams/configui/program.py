"""What the setup page knows about a program, and the result of one check."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from temporalio.envconfig import ClientConnectConfig

from ..settings import Env, Program


@dataclass
class TestField:
    """An extra input for the Test. kind is "text", or "instance": a choice of the family's instances
    on the page (family is its prefix), or none."""

    __test__ = False  # not a pytest test class

    id: str
    label: str
    help: str
    kind: str
    placeholder: str = ""
    family: str = ""

    def to_json(self) -> dict[str, str]:
        out = {"id": self.id, "label": self.label, "help": self.help, "kind": self.kind}
        if self.placeholder:
            out["placeholder"] = self.placeholder
        if self.family:
            out["family"] = self.family
        return out


@dataclass
class Check:
    """One part of a Test. problems would stop the program or its callers; warnings are worth
    knowing but may be fine; passed says what was checked and found right. skipped, if set, says
    why the check didn't run."""

    title: str
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)
    skipped: str = ""

    def to_json(self) -> dict[str, Any]:
        # Empty ones are left out: index.html tests them for truth, and [] is true in JavaScript.
        out: dict[str, Any] = {"title": self.title}
        for key in ("problems", "warnings", "passed", "skipped"):
            if value := getattr(self, key):
                out[key] = value
        return out


@dataclass
class ConfigProgram:
    """One of the repo's programs, as the page shows and tests it. connector.py lists them."""

    settings: Program
    client_config: Callable[[Env], ClientConnectConfig] | None = None
    """Loads the Temporal client configuration from env as the program does. None if the program
    doesn't connect to Temporal; the Test then doesn't either."""
    task_queue: Callable[[Env], str] | None = None
    """The task queue the program's Nexus endpoint must target, given env. None if no endpoint
    targets the program."""
    endpoint_name: str = ""
    endpoint_description_file: str = ""
    """For the command the Test suggests for creating a missing endpoint."""
    test_fields: list[TestField] = field(default_factory=list)
    check: Callable[[Env, Mapping[str, str]], Awaitable[Check]] | None = None
    """The program's own check after the settings and Temporal: whatever it can try without
    running. It gets the test fields' values."""
