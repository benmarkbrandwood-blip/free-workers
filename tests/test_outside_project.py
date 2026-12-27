"""The MCP server runs in the caller's directory, so config must not depend on it."""

import httpx
import pytest

from fw import config
from fw.api_client import ApiClient, ProviderError
from fw.cli_runner import resolve_binary
from fw.config import PROJECT_ROOT, _find_project_root, load_providers
from fw.quota import QuotaTracker


def test_config_and_state_found_from_another_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert load_providers()
    assert QuotaTracker()._db == PROJECT_ROOT / "state" / "usage.db"
    assert not (tmp_path / "state").exists()


def test_installed_package_uses_home_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("FW_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    assert _find_project_root(tmp_path / "site-packages") == tmp_path / ".free-workers"


def test_bundled_defaults_leave_cli_agents_off(tmp_path, monkeypatch):
    source = PROJECT_ROOT / "config" / "providers.toml"
    (tmp_path / "providers.toml").write_text(source.read_text())
    monkeypatch.setattr(config, "BUNDLED_DIR", tmp_path)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path / "empty")

    providers = config.load_providers()

    assert providers["groq"]["enabled"]
    assert not any(c["enabled"] for c in providers.values() if c["kind"] == "cli")


def test_missing_binary_path_falls_back_to_path_lookup():
    assert resolve_binary({"binary_path": "~/no/such/tool", "command": "sh"}).endswith("/sh")


def test_list_shaped_error_body_is_a_provider_error(monkeypatch):
    client = ApiClient({"base_url": "http://x", "model": "m"})
    response = httpx.Response(400, json=[{"error": {"message": "API key not valid"}}])
    monkeypatch.setattr(client, "_post", lambda payload: response)

    with pytest.raises(ProviderError, match="API key not valid"):
        client.chat([])


def test_init_writes_cli_agents_disabled(tmp_path, monkeypatch):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    for name in ("providers.toml", "policy.toml"):
        (bundled / name).write_text((PROJECT_ROOT / "config" / name).read_text())
    monkeypatch.setattr(config, "BUNDLED_DIR", bundled)

    config.init_home(tmp_path / "home")
    providers = config.load_providers(tmp_path / "home" / "config")

    assert providers["groq"]["enabled"]
    assert not any(c["enabled"] for c in providers.values() if c["kind"] == "cli")
