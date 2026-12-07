"""The Temporal section of a program that connects with the Temporal SDK's envconfig. A port of the
Go connectors' settings/temporal.go, with Python's list of variables."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import Section

TEMPORAL_CONFIG_FILE_ENV_VAR = "TEMPORAL_CONFIG_FILE"
TEMPORAL_PROFILE_ENV_VAR = "TEMPORAL_PROFILE"
TEMPORAL_GRPC_META_PREFIX = "TEMPORAL_GRPC_META_"
"""Starts each variable that sets a gRPC header on every call."""


@dataclass
class Temporal:
    """How a program connects to Temporal: with temporalio's envconfig
    (`ClientConfig.load_client_connect_config`), as the temporal CLI does, from the TEMPORAL_*
    variables and the CLI's profile file, a variable that is set overriding the file. Its section
    lists every variable envconfig reads (the Temporal SDK's core, `envconfig.rs`), except
    TEMPORAL_CODEC_ENDPOINT and TEMPORAL_CODEC_AUTH, which the Python SDK reads and drops. Unlike
    Go's, Python's envconfig doesn't read TEMPORAL_CLIENT_AUTHORITY. The variables have no parse
    function: envconfig reads them, through the Env the program hands it, and reports what is
    wrong when the program connects."""

    namespace: str
    """The program's namespace when neither TEMPORAL_NAMESPACE nor the profile sets one."""
    namespace_help: str
    """Explains TEMPORAL_NAMESPACE for the program."""
    docs: str = ""
    """Markdown added to TEMPORAL_ADDRESS's help in the docs, such as a link to the repo's section
    on connecting to Temporal Cloud."""

    def section(self) -> Section:
        from . import Family, Member, Section, Variable

        return Section(
            "Temporal",
            variables=[
                Variable(
                    name="TEMPORAL_ADDRESS",
                    default="localhost:7233",
                    help="The Temporal frontend's `host:port`; for Temporal Cloud, the namespace's gRPC endpoint. "
                    "The Temporal SDK's `envconfig` reads this and every variable below as the `temporal` CLI does: "
                    "each one that is set overrides the profile file's value.",
                    docs=self.docs,
                ),
                Variable(name="TEMPORAL_NAMESPACE", default=self.namespace, help=self.namespace_help),
                Variable(
                    name="TEMPORAL_API_KEY",
                    default="none",
                    secret=True,
                    help="An API key, for a Temporal Cloud namespace that uses API key authentication. Turns on TLS "
                    "unless `TEMPORAL_TLS` is `false`.",
                ),
                Variable(
                    name=TEMPORAL_PROFILE_ENV_VAR,
                    default="default",
                    help="The profile to read from the profile file. If it is set and the file has no such profile, "
                    "the program can't connect; `default` may be missing.",
                ),
                Variable(
                    name=TEMPORAL_CONFIG_FILE_ENV_VAR,
                    default="temporalio/temporal.toml in the user's config directory",
                    help="The profile file, which `temporal config set` writes. A missing file is fine: only the "
                    "variables apply. The user's config directory is `~/.config` on Linux (or `$XDG_CONFIG_HOME`), "
                    "`~/Library/Application Support` on macOS and `%APPDATA%` on Windows.",
                ),
                Variable(
                    name="TEMPORAL_TLS",
                    default="on with an API key or any TLS setting, else off",
                    help="`true` or `1` to connect with TLS, `false` or `0` not to. Any other value is ignored.",
                ),
                Variable(
                    name="TEMPORAL_TLS_CLIENT_CERT_PATH",
                    default="none",
                    help="The path to the client certificate for mTLS, with `TEMPORAL_TLS_CLIENT_KEY_PATH`.",
                ),
                Variable(
                    name="TEMPORAL_TLS_CLIENT_CERT_DATA",
                    default="none",
                    help="The client certificate for mTLS itself, in PEM, instead of a path, with "
                    "`TEMPORAL_TLS_CLIENT_KEY_DATA`.",
                ),
                Variable(
                    name="TEMPORAL_TLS_CLIENT_KEY_PATH",
                    default="none",
                    help="The path to the client certificate's private key, with `TEMPORAL_TLS_CLIENT_CERT_PATH`.",
                ),
                Variable(
                    name="TEMPORAL_TLS_CLIENT_KEY_DATA",
                    default="none",
                    secret=True,
                    help="The client certificate's private key itself, in PEM, instead of a path, with "
                    "`TEMPORAL_TLS_CLIENT_CERT_DATA`.",
                ),
                Variable(
                    name="TEMPORAL_TLS_SERVER_CA_CERT_PATH",
                    default="the system's",
                    help="The path to the CA certificate to verify the server with, for a server whose certificate "
                    "the system doesn't trust.",
                ),
                Variable(
                    name="TEMPORAL_TLS_SERVER_CA_CERT_DATA",
                    default="the system's",
                    help="The CA certificate itself, in PEM, instead of a path.",
                ),
                Variable(
                    name="TEMPORAL_TLS_SERVER_NAME",
                    default="the address's host",
                    help="The name to expect on the server's certificate, and to send as SNI.",
                ),
                Variable(
                    name="TEMPORAL_TLS_DISABLE_HOST_VERIFICATION",
                    default="false",
                    help="Has no effect in the Python SDK: `envconfig` reads it, but the Python client doesn't take "
                    "it, so the server's certificate must still name the host. Like any `TEMPORAL_TLS_*` variable, "
                    "setting it turns on TLS.",
                ),
            ],
            families=[
                Family(
                    prefix=TEMPORAL_GRPC_META_PREFIX,
                    members=[Member(label="Value", secret=True, help="The header's value.")],
                    help=f"gRPC headers sent with every call to Temporal: `{TEMPORAL_GRPC_META_PREFIX}<NAME>` sends "
                    "header `<name>`, lower case with `-` for `_`. Shown as secrets, since a header can hold "
                    "credentials.",
                    add_button="Add gRPC header",
                    add_help="Name the header in upper-case letters, digits and underscores; an underscore becomes a "
                    "hyphen. X_TENANT sends the header x-tenant.",
                    example="X_TENANT",
                )
            ],
        )
