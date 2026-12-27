"""The MCP server runs in the caller's directory, so config must not depend on it."""

from fw.config import PROJECT_ROOT, _find_project_root, load_providers
from fw.quota import QuotaTracker


def test_config_and_state_found_from_another_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert load_providers()
    assert QuotaTracker()._db == PROJECT_ROOT / "state" / "usage.db"
    assert not (tmp_path / "state").exists()


def test_install_without_bundled_config_uses_current_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert _find_project_root(tmp_path / "site-packages") == tmp_path
