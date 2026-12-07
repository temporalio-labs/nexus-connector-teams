"""Declares the environment variables a program reads, each with its help text, default, whether it
is required or secret, and how to check it, and reads them.

One declaration serves three readers:

- The program loads its configuration with `Program.load`, which checks every variable, family and
  rule and reports every problem at once, then reads each parsed value with `Variable.value`.
- The setup page (`nexus_connector_teams.configui`) shows the same Program, and its Test calls the
  same `load` with the page's values in place of the process's.
- docs/setup.md's table of variables is generated from it (see `markdown`).

So a new variable goes in the program's settings list only (`config.py`). This package is a port of
the Go connectors' `settings` package; keep the two alike.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from .docs import END_MARKER, START_MARKER, markdown, replace_generated
from .env import Env, get, os_env
from .mask import mask_url_password
from .temporal import (
    TEMPORAL_CONFIG_FILE_ENV_VAR,
    TEMPORAL_GRPC_META_PREFIX,
    TEMPORAL_PROFILE_ENV_VAR,
    Temporal,
)

__all__ = [
    "END_MARKER",
    "INSTANCE_NAME_PATTERN",
    "START_MARKER",
    "Env",
    "Family",
    "Member",
    "Program",
    "Section",
    "SettingsError",
    "TEMPORAL_CONFIG_FILE_ENV_VAR",
    "TEMPORAL_GRPC_META_PREFIX",
    "TEMPORAL_PROFILE_ENV_VAR",
    "Temporal",
    "Values",
    "Variable",
    "external_value",
    "get",
    "markdown",
    "mask_url_password",
    "os_env",
    "replace_generated",
]

T = TypeVar("T")

INSTANCE_NAME_PATTERN = "^[A-Z][A-Z0-9_]*$"
"""What the setup page accepts as a family instance's new name: upper-case letters, digits and
underscores, starting with a letter. It mustn't end in a member's suffix either. The program accepts
any name that is set; this keeps new ones conventional and unambiguous."""


class SettingsError(ValueError):
    """Every problem `Program.load` found, one per line of its message."""

    def __init__(self, problems: Sequence[str]) -> None:
        message = "\n".join(problems)
        super().__init__(message)
        self.problems: list[str] = message.split("\n")


@dataclass(eq=False)
class Variable(Generic[T]):
    """One environment variable a program reads."""

    name: str
    help: str = ""
    """Explains the variable for people, on the setup page and in the docs. Write `NAME` in
    backticks for code; the page shows it as code too."""
    default: str = ""
    """What applies when the variable is unset, for people, such as "5" or "none"."""
    required: str = ""
    """"" if optional, "yes" if required, or the condition under which it is. For people: `parse`
    enforces it, so its error can say what to set."""
    secret: bool = False
    """A secret's value is never shown, logged, or sent to the setup page."""
    docs: str = ""
    """Markdown added after `help` in the generated docs only, such as a link to more detail."""
    external: str = ""
    """What reads the variable straight from the process's environment, such as "MSAL (requests)",
    for a variable that a library reads and that the program can't hand an Env to. The program's
    own code never reads it. The setup page shows its value from the environment it was started
    in, read-only, and its Test runs with that value, as the program would where it is set. "" for
    a variable the program reads through an Env."""
    aliases: list[str] = field(default_factory=list)
    """Other names `external` reads the same setting under, in order, when this one is unset or
    empty, such as https_proxy for HTTPS_PROXY. Only for an external variable."""
    aliases_first: bool = False
    """Whether `external` reads the aliases before the name: an alias that is set wins, even set
    empty, which turns the setting off. Python's urllib reads proxy variables so: https_proxy
    before HTTPS_PROXY. Not in the Go package, whose libraries read the name first."""
    mask: Callable[[str], tuple[str, list[str]]] | None = None
    """For an external variable that holds a secret only in part, such as a proxy URL with a
    password: returns the value with the secret parts masked, for showing, and the secret parts,
    which the setup page removes from anything it shows. See `mask_url_password`. A wholly secret
    variable sets `secret` instead."""
    parse: Callable[[str], T] | None = None
    """Checks the value ("" when unset) and returns it parsed, or raises ValueError naming the
    variable and never quoting a secret's value. None for a variable listed only to explain it,
    such as one the Temporal SDK reads."""

    def check(self, value: str) -> str | None:
        """What is wrong with value ("" meaning unset), or None if nothing is."""
        if self.parse is None:
            return None
        try:
            self.parse(value)
        except ValueError as e:
            return str(e)
        return None

    def get(self, env: Env) -> T:
        """Reads and parses the variable from env alone, without the rest of its program."""
        if self.parse is None:
            raise TypeError(f"{self.name} is listed only to explain it; it has no parsed value")
        return self.parse(get(env, self.name))

    def value(self, values: Values) -> T:
        """The variable's parsed value in values, which `Program.load` made."""
        return values.of(self)


@dataclass(frozen=True)
class Member:
    """One variable of each of a family's instances: the prefix, the instance's name, then suffix."""

    suffix: str = ""
    """"" for the variable named by the prefix and the instance alone."""
    label: str = ""
    """A short name for the setup page, such as "Secret" or "Allowed domains"."""
    help: str = ""
    placeholder: str = ""
    """An example value for the setup page's empty field."""
    required: str = ""
    secret: bool = False


@dataclass(eq=False)
class Family(Generic[T]):
    """A set of variables that share a prefix and a name chosen by whoever sets them, such as a
    secret and the hosts it may be sent to: PREFIX_<NAME> and PREFIX_<NAME>_DOMAINS. Each Member is
    one variable of every instance, NAME being the instance. Read a member with `lookup`, not by
    building its name and reading the environment."""

    prefix: str
    members: list[Member]
    help: str = ""
    add_button: str = ""
    """Labels the setup page's button that adds an instance."""
    add_help: str = ""
    """Explains, in the add dialog, what to name an instance."""
    example: str = ""
    """An instance name, such as STRIPE."""
    docs: str = ""
    parse: Callable[[Env], T] | None = None
    """Checks every instance in env together and returns them parsed, or raises ValueError naming
    variables and never quoting a secret's value."""

    def name(self, instance: str, member: Member) -> str:
        """The variable of member for instance."""
        return self.prefix + instance + member.suffix

    def split(self, name: str) -> tuple[str, Member] | None:
        """The instance and member a variable name belongs to, or None. A member with a suffix wins
        over one without: with members "" and "_DOMAINS", X_DOMAINS is the second member of X."""
        if not name.startswith(self.prefix):
            return None
        rest = name[len(self.prefix) :]
        bare: Member | None = None
        for m in self.members:
            if m.suffix == "":
                bare = m
                continue
            if rest.endswith(m.suffix):
                instance = rest[: -len(m.suffix)]
                return (instance, m) if instance else None  # no instance: the prefix and a suffix alone
        if bare is None or rest == "":
            return None
        return rest, bare

    def instances(self, env: Env) -> list[str]:
        """The names of the instances with any member set in env, sorted."""
        return sorted({split[0] for name in env if (split := self.split(name)) is not None})

    def lookup(self, env: Env, name: str) -> str | None:
        """The variable name's value if it is one of the family's members and set, else None. A name
        outside the family is never read."""
        if self.split(name) is None:
            return None
        return env.get(name)

    def get(self, env: Env) -> T:
        """Reads and parses the instances from env alone, without the rest of its program."""
        if self.parse is None:
            raise TypeError(f"{self.prefix}* has no parse function")
        return self.parse(env)

    def value(self, values: Values) -> T:
        """The family's parsed value in values, which `Program.load` made."""
        return values.of(self)


@dataclass
class Section:
    """A group of variables and families shown under one heading."""

    title: str
    variables: list[Variable[Any]] = field(default_factory=list)
    families: list[Family[Any]] = field(default_factory=list)


class Values:
    """A program's parsed settings, from `Program.load`. Read one with its Variable or Family."""

    def __init__(self) -> None:
        self._parsed: dict[object, Any] = {}

    def of(self, setting: Variable[T] | Family[T]) -> T:
        try:
            return self._parsed[setting]
        except KeyError:
            raise KeyError("not one of the loaded program's settings") from None


@dataclass
class Program:
    """One program and every environment variable it reads, in sections, in the order the setup
    page and the docs show them."""

    id: str
    """Short and unique among a repo's programs, such as "outbound"."""
    name: str
    """For people, such as "Outbound Connector"."""
    command: str
    """How to run it, such as "uv run nexus-connector-teams"."""
    sections: list[Section]
    rules: list[Callable[[Env], None]] = field(default_factory=list)
    """Check variables against each other once each is valid on its own, such as "set A or B, not
    both". Each raises ValueError listing every problem it finds, one per line."""

    def load(self, env: Env) -> Values:
        """Checks every variable, family and rule in env and returns their parsed values. Raises
        SettingsError listing every problem at once, one per line; runs the rules only if every
        variable and family is valid."""
        values = Values()
        problems: list[str] = []
        for s in self.sections:
            for v in s.variables:
                if v.parse is None:
                    continue
                try:
                    values._parsed[v] = v.parse(get(env, v.name))
                except ValueError as e:
                    problems.append(str(e))
            for f in s.families:
                if f.parse is None:
                    continue
                try:
                    values._parsed[f] = f.parse(env)
                except ValueError as e:
                    problems.append(str(e))
        if problems:
            raise SettingsError(problems)
        for rule in self.rules:
            try:
                rule(env)
            except ValueError as e:
                problems.append(str(e))
        if problems:
            raise SettingsError(problems)
        return values

    def variables(self) -> list[Variable[Any]]:
        """Every variable the program lists, in order."""
        return [v for s in self.sections for v in s.variables]

    def families(self) -> list[Family[Any]]:
        """Every family the program lists, in order."""
        return [f for s in self.sections for f in s.families]

    def external(self, name: str) -> Variable[Any] | None:
        """The program's external variable that name is, or is an alias of, or None."""
        for v in self.variables():
            if v.external and (v.name == name or name in v.aliases):
                return v
        return None

    def owns(self, name: str) -> bool:
        """Whether name is one of the program's variables or a member of one of its families."""
        return self._secret(name) is not None

    def is_secret(self, name: str) -> bool:
        """Whether name is a secret variable of the program, or a secret member of a family."""
        return self._secret(name) is True

    def _secret(self, name: str) -> bool | None:
        for v in self.variables():
            if v.name == name:
                return v.secret
        for f in self.families():
            if (split := f.split(name)) is not None:
                return split[1].secret
        return None


def external_value(env: Env, v: Variable[Any]) -> tuple[str, str]:
    """v's value in env as `v.external` reads it, and the name it was read under: v's own if it is
    set and not empty, else its first alias's that is; with `aliases_first`, the first alias that
    is set, even empty, else v's own if not empty. The name is "" if none is set."""
    if v.aliases_first:
        for name in v.aliases:
            if name in env:
                value = env[name]
                return (value, name) if value else ("", "")
        value = get(env, v.name)
        return (value, v.name) if value else ("", "")
    for name in [v.name, *v.aliases]:
        if value := get(env, name):
            return value, name
    return "", ""
