"""Unit tests for configui/temporal.py utility functions (no network required)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from temporalio.envconfig import ClientConfigProfile, ClientConfigTLS

from nexus_connector_teams.configui.temporal import (
    default_config_file_path,
    profile_summary,
    profile_variables,
)
from nexus_connector_teams.settings import TEMPORAL_GRPC_META_PREFIX

# profile_summary: branch coverage


def _pj(**kwargs: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "file": "/some/temporal.toml",
        "profile": "default",
        "error": "",
        "exists": True,
        "found": True,
        "values": {},
        "secretsSet": {},
    }
    base.update(kwargs)
    return base


def test_profile_summary_no_file() -> None:
    result = profile_summary(_pj(file=""))
    assert "No Temporal profile file (no user config directory)" in result


def test_profile_summary_error() -> None:
    result = profile_summary(_pj(error="permission denied"))
    assert "Couldn't read" in result
    assert "permission denied" in result


def test_profile_summary_file_missing() -> None:
    result = profile_summary(_pj(exists=False))
    assert "No Temporal profile file at" in result
    assert "TEMPORAL_* variables apply" in result


def test_profile_summary_profile_not_found() -> None:
    result = profile_summary(_pj(found=False))
    assert "has no profile" in result


def test_profile_summary_profile_sets_nothing() -> None:
    result = profile_summary(_pj(values={}, secretsSet={}))
    assert "sets nothing" in result


def test_profile_summary_profile_sets_values() -> None:
    result = profile_summary(_pj(values={"TEMPORAL_ADDRESS": "localhost:7233"}, secretsSet={"TEMPORAL_API_KEY": True}))
    assert "sets TEMPORAL_ADDRESS, TEMPORAL_API_KEY" in result
    assert "overridden by its variable" in result


# default_config_file_path: darwin and linux paths


def test_default_config_file_path_darwin_with_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    result = default_config_file_path({"HOME": "/Users/alice"})
    assert result == "/Users/alice/Library/Application Support/temporalio/temporal.toml"


def test_default_config_file_path_darwin_no_home_no_passwd(monkeypatch: pytest.MonkeyPatch) -> None:
    import nexus_connector_teams.configui.temporal as temporal_module

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(temporal_module, "_passwd_home", lambda: "")
    result = default_config_file_path({})
    assert result == ""


def test_default_config_file_path_linux_with_xdg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = default_config_file_path({"HOME": "/home/alice", "XDG_CONFIG_HOME": "/custom/config"})
    assert result == "/custom/config/temporalio/temporal.toml"


def test_default_config_file_path_linux_xdg_relative_uses_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = default_config_file_path({"HOME": "/home/alice", "XDG_CONFIG_HOME": "relative"})
    assert result == "/home/alice/.config/temporalio/temporal.toml"


def test_default_config_file_path_linux_no_xdg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = default_config_file_path({"HOME": "/home/bob"})
    assert result == "/home/bob/.config/temporalio/temporal.toml"


# profile_variables: base fields, TLS, grpc_meta


def test_profile_variables_base() -> None:
    prof = ClientConfigProfile(address="localhost:7233", namespace="connectors", api_key="key-1")
    result = profile_variables(prof)
    assert result["TEMPORAL_ADDRESS"] == "localhost:7233"
    assert result["TEMPORAL_NAMESPACE"] == "connectors"
    assert result["TEMPORAL_API_KEY"] == "key-1"
    assert "TEMPORAL_TLS" not in result


def test_profile_variables_empty_profile() -> None:
    prof = ClientConfigProfile()
    result = profile_variables(prof)
    assert result["TEMPORAL_ADDRESS"] == ""
    assert result["TEMPORAL_NAMESPACE"] == ""
    assert result["TEMPORAL_API_KEY"] == ""


def test_profile_variables_tls_disabled() -> None:
    prof = ClientConfigProfile(tls=ClientConfigTLS(disabled=True))
    assert profile_variables(prof)["TEMPORAL_TLS"] == "false"


def test_profile_variables_tls_enabled_with_paths_and_server_name(tmp_path: Path) -> None:
    cert = tmp_path / "client.pem"
    key = tmp_path / "client.key"
    ca = tmp_path / "ca.pem"
    prof = ClientConfigProfile(
        tls=ClientConfigTLS(client_cert=cert, client_private_key=key, server_root_ca_cert=ca, server_name="my-server")
    )
    result = profile_variables(prof)
    assert result["TEMPORAL_TLS"] == "true"
    assert result["TEMPORAL_TLS_CLIENT_CERT_PATH"] == str(cert)
    assert result["TEMPORAL_TLS_CLIENT_KEY_PATH"] == str(key)
    assert result["TEMPORAL_TLS_SERVER_CA_CERT_PATH"] == str(ca)
    assert result["TEMPORAL_TLS_SERVER_NAME"] == "my-server"


def test_profile_variables_tls_data_as_bytes_and_str() -> None:
    prof = ClientConfigProfile(tls=ClientConfigTLS(client_private_key=b"key-bytes", client_cert="cert-text"))
    result = profile_variables(prof)
    assert result["TEMPORAL_TLS"] == "true"
    assert result["TEMPORAL_TLS_CLIENT_KEY_DATA"] == "key-bytes"
    assert result["TEMPORAL_TLS_CLIENT_CERT_DATA"] == "cert-text"
    assert "TEMPORAL_TLS_SERVER_CA_CERT_PATH" not in result
    assert "TEMPORAL_TLS_SERVER_CA_CERT_DATA" not in result
    assert result["TEMPORAL_TLS_SERVER_NAME"] == ""


def test_profile_variables_grpc_meta() -> None:
    prof = ClientConfigProfile(grpc_meta={"x-tenant-id": "tenant-abc", "authorization": "Bearer tok"})
    result = profile_variables(prof)
    assert result[TEMPORAL_GRPC_META_PREFIX + "X_TENANT_ID"] == "tenant-abc"
    assert result[TEMPORAL_GRPC_META_PREFIX + "AUTHORIZATION"] == "Bearer tok"
