"""The settings package: Program.load, families, and the docs tables. A port of the Go connectors'
settings_test.go."""

from __future__ import annotations

import pytest

from nexus_connector_teams.settings import (
    END_MARKER,
    START_MARKER,
    Env,
    Family,
    Member,
    Program,
    Section,
    SettingsError,
    Variable,
    external_value,
    markdown,
    mask_url_password,
    os_env,
    replace_generated,
)


def _count(value: str) -> int:
    if value == "":
        return 1
    try:
        return int(value)
    except ValueError:
        raise ValueError(f'COUNT must be a number; got "{value}"') from None


def _keys(env: Env) -> list[str]:
    problems = [
        f"{name} needs {name}_HOSTS"
        for name in sorted(env)
        if name.startswith("KEY_") and not name.endswith("_HOSTS") and not env.get(name + "_HOSTS")
    ]
    if problems:
        raise ValueError("\n".join(problems))
    return ["parsed"]


def _not_seven(env: Env) -> None:
    if env.get("COUNT") == "7":
        raise ValueError("COUNT can't be 7 with the others")


def program() -> tuple[Program, Variable[int], Family[list[str]]]:
    """A typed variable, a display-only one, a family, and a rule."""
    count = Variable(name="COUNT", default="1", parse=_count)
    keys = Family(prefix="KEY_", members=[Member(secret=True), Member(suffix="_HOSTS")], parse=_keys)
    p = Program(
        id="p",
        name="P",
        command="run p",
        sections=[
            Section("A", variables=[count, Variable(name="SHOWN_ONLY", secret=True)]),
            Section("B", families=[keys]),
        ],
        rules=[_not_seven],
    )
    return p, count, keys


def test_load_parses_every_value() -> None:
    p, count, keys = program()
    values = p.load({"COUNT": "3", "KEY_A": "s", "KEY_A_HOSTS": "x"})
    assert count.value(values) == 3
    assert keys.value(values) == ["parsed"]

    assert count.value(p.load({})) == 1, "the default"


def test_load_reports_every_problem() -> None:
    """Every variable and family is checked before load fails, so one error lists every problem."""
    p, _, _ = program()
    with pytest.raises(SettingsError) as e:
        p.load({"COUNT": "x", "KEY_A": "s"})
    assert str(e.value) == 'COUNT must be a number; got "x"\nKEY_A needs KEY_A_HOSTS'
    assert e.value.problems == ['COUNT must be a number; got "x"', "KEY_A needs KEY_A_HOSTS"]


def test_load_rules_run_once_every_variable_is_valid() -> None:
    p, _, _ = program()
    with pytest.raises(SettingsError, match="^COUNT can't be 7 with the others$"):
        p.load({"COUNT": "7"})
    with pytest.raises(SettingsError, match="^KEY_A needs KEY_A_HOSTS$"):
        p.load({"COUNT": "7", "KEY_A": "s"})  # a rule doesn't run on invalid values


def test_variable_get() -> None:
    _, count, _ = program()
    assert count.get({"COUNT": "5", "OTHER": "x"}) == 5
    with pytest.raises(ValueError):
        count.get({"COUNT": "five"})


def test_variable_check() -> None:
    _, count, _ = program()
    assert count.check("2") is None
    assert count.check("two") == 'COUNT must be a number; got "two"'
    assert Variable(name="SHOWN_ONLY").check("anything") is None


def test_family_split() -> None:
    f = Family(prefix="KEY_", members=[Member(label="secret"), Member(suffix="_HOSTS", label="hosts")])
    for name, want in {
        "KEY_A": ("A", "secret"),
        "KEY_A_HOSTS": ("A", "hosts"),
        "KEY_A_HOSTS_HOSTS": ("A_HOSTS", "hosts"),
        "KEY_LONG_NAME": ("LONG_NAME", "secret"),
    }.items():
        split = f.split(name)
        assert split is not None, name
        assert (split[0], split[1].label) == want, name
    for name in ["KEY_", "KEY__HOSTS", "OTHER_A", "KEYA"]:
        assert f.split(name) is None, name


def test_family_instances_and_lookup() -> None:
    f = Family(prefix="KEY_", members=[Member(), Member(suffix="_HOSTS")])
    env = {"KEY_B": "1", "KEY_A_HOSTS": "h", "KEY_C": "", "OTHER": "o"}
    assert f.instances(env) == ["A", "B", "C"], "any member set, even empty"
    assert f.lookup(env, "KEY_B") == "1"
    assert f.lookup(env, "OTHER") is None, "a name outside the family is never read"


def test_program_owns_and_is_secret() -> None:
    p, _, _ = program()
    assert p.owns("COUNT")
    assert not p.is_secret("COUNT")
    assert p.is_secret("SHOWN_ONLY")
    assert p.is_secret("KEY_X")
    assert p.owns("KEY_X_HOSTS")
    assert not p.is_secret("KEY_X_HOSTS")
    assert not p.owns("HOME")


def test_os_env_never_shows_values_in_its_repr() -> None:
    assert repr(os_env()) == "os_env()"


def test_markdown() -> None:
    p, count, keys = program()
    count.help = "How many | pipes"
    count.docs = "[More](x.md)."
    keys.help = "Keys and their hosts."
    keys.members[1] = Member(suffix="_HOSTS", required="for each key")
    assert markdown(p) == (
        "### A\n\n"
        "| Variable | Required | Default | Meaning |\n|---|---|---|---|\n"
        "| `COUNT` |  | 1 | How many \\| pipes [More](x.md). |\n"
        "| `SHOWN_ONLY` (secret) |  |  |  |\n\n"
        "### B\n\nKeys and their hosts.\n\n"
        "| Variable | Required | Default | Meaning |\n|---|---|---|---|\n"
        "| `KEY_<NAME>` (secret) |  |  |  |\n"
        "| `KEY_<NAME>_HOSTS` | for each key |  |  |\n\n"
    )


def test_markdown_names_each_of_several_programs() -> None:
    p, _, _ = program()
    assert markdown(p, p).startswith("**P** (`run p`):\n\n### A\n\n")


def test_replace_generated() -> None:
    doc = f"intro\n{START_MARKER}\nold\n{END_MARKER}\nrest\n"
    assert replace_generated(doc, "new\n") == f"intro\n{START_MARKER}\nnew\n{END_MARKER}\nrest\n"
    with pytest.raises(ValueError):
        replace_generated("no markers", "x")


def test_external() -> None:
    proxy = Variable(name="HTTPS_PROXY", external="Go", aliases=["https_proxy"])
    p = Program("p", "P", "run p", [Section("A", variables=[Variable(name="COUNT"), proxy])])
    assert p.external("HTTPS_PROXY") is proxy
    assert p.external("https_proxy") is proxy
    assert p.external("COUNT") is None, "not external"
    assert p.external("HOME") is None
    assert p.owns("HTTPS_PROXY") and not p.owns("https_proxy"), "as Go's Owns: the name, not its aliases"

    for env, want in [
        ({"HTTPS_PROXY": "a", "https_proxy": "b"}, ("a", "HTTPS_PROXY")),
        ({"HTTPS_PROXY": "", "https_proxy": "b"}, ("b", "https_proxy")),  # empty counts as unset
        ({"https_proxy": "b"}, ("b", "https_proxy")),
        ({}, ("", "")),
    ]:
        assert external_value(env, proxy) == want, env


def test_external_aliases_first_reads_as_pythons_urllib() -> None:
    """urllib.request.getproxies: the lower-case name wins when set, even empty."""
    proxy = Variable(name="HTTPS_PROXY", external="urllib", aliases=["https_proxy"], aliases_first=True)
    for env, want in [
        ({"HTTPS_PROXY": "a", "https_proxy": "b"}, ("b", "https_proxy")),
        ({"HTTPS_PROXY": "a", "https_proxy": ""}, ("", "")),
        ({"HTTPS_PROXY": "a"}, ("a", "HTTPS_PROXY")),
        ({"HTTPS_PROXY": ""}, ("", "")),
        ({}, ("", "")),
    ]:
        assert external_value(env, proxy) == want, env


def test_mask_url_password() -> None:
    for value, want in {
        "http://user:pw@proxy.example:8080": ("http://user:****@proxy.example:8080", ["pw"]),
        "http://user:p%40ss@proxy:8080/path?q=@x": ("http://user:****@proxy:8080/path?q=@x", ["p%40ss", "p@ss"]),
        "http://user:p@ss@proxy:8080": ("http://user:****@proxy:8080", ["p@ss"]),
        "http://user:p%zz@proxy:8080": ("http://user:****@proxy:8080", ["p%zz"]),  # a bad escape: as written only
        "user:pw@proxy:8080": ("user:****@proxy:8080", ["pw"]),
        "http://user@proxy:8080": ("http://user@proxy:8080", []),
        "http://user:@proxy:8080": ("http://user:@proxy:8080", []),
        "http://proxy.example:8080": ("http://proxy.example:8080", []),
        "proxy.example:8080": ("proxy.example:8080", []),
    }.items():
        assert mask_url_password(value) == want, value


def test_markdown_external() -> None:
    p = Program(
        "p",
        "P",
        "run p",
        [
            Section(
                "A",
                variables=[
                    Variable(name="PROXY", help="A proxy.", external="Go's HTTP client", aliases=["proxy"]),
                    Variable(name="P2", help="Another.", external="urllib", aliases=["p2"], aliases_first=True),
                    Variable(name="BUNDLE", help="CAs.", external="requests"),
                ],
            )
        ],
    )
    assert markdown(p) == (
        "### A\n\n| Variable | Required | Default | Meaning |\n|---|---|---|---|\n"
        "| `PROXY` |  |  | *Read by Go's HTTP client from the process's environment; also as `proxy` when unset or "
        "empty.* A proxy. |\n"
        "| `P2` |  |  | *Read by urllib from the process's environment; first as `p2`, which wins when set, even "
        "empty.* Another. |\n"
        "| `BUNDLE` |  |  | *Read by requests from the process's environment.* CAs. |\n\n"
    )
