"""The environment variables a program reads its settings from.

An Env is any mapping of variable names to values: the process's environment (`os_env()`), or any
other, such as a plain dict holding the values on the setup page. The Temporal SDK's envconfig
takes the same mapping, so the Temporal client configuration loads from the same variables.

This is the only module outside tests and generated code that reads the process's environment;
tests/test_settings_nobypass.py fails if another one does. Read a variable through a Program, a
Variable, a Family, or `get`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping

Env = Mapping[str, str]
"""Environment variables by name. A dict is one; `os_env()` is the process's."""


class _OSEnv(Mapping[str, str]):
    """The process's environment, read afresh on every lookup."""

    def __getitem__(self, name: str) -> str:
        return os.environ[name]

    def __iter__(self) -> Iterator[str]:
        return iter(list(os.environ))

    def __len__(self) -> int:
        return len(os.environ)

    def __repr__(self) -> str:
        # Never the values: some are secrets.
        return "os_env()"


def os_env() -> Env:
    """The process's environment."""
    return _OSEnv()


def get(env: Env, name: str) -> str:
    """The variable's value in env, or "" if it is unset."""
    return env.get(name, "")
