import os

import pytest
from pydantic import ValidationError

from nova.config import Settings


def test_database_url_defaults_to_file_in_data_dir(settings, tmp_path):
    assert settings.db_url == f"sqlite+aiosqlite:///{(tmp_path / 'nova.db').as_posix()}"


def test_database_url_override(tmp_path):
    custom = Settings(_env_file=None, data_dir=tmp_path, database_url="sqlite+aiosqlite:///x.db")
    assert custom.db_url == "sqlite+aiosqlite:///x.db"


def test_environment_variables_are_read(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_LOG_LEVEL", "debug")
    monkeypatch.setenv("NOVA_LOG_JSON", "true")
    monkeypatch.setenv("NOVA_DATA_DIR", str(tmp_path))
    loaded = Settings(_env_file=None)
    assert loaded.log_level == "DEBUG"
    assert loaded.log_json is True
    assert loaded.data_dir == tmp_path


def test_invalid_log_level_is_rejected(tmp_path):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, data_dir=tmp_path, log_level="LOUD")


def test_ensure_dirs_creates_data_and_log_dirs(tmp_path):
    target = tmp_path / "nested" / "nova"
    Settings(_env_file=None, data_dir=target).ensure_dirs()
    assert target.is_dir()
    assert (target / "logs").is_dir()


def test_log_file_is_none_when_file_logging_is_disabled(tmp_path):
    assert Settings(_env_file=None, data_dir=tmp_path, log_to_file=False).log_file is None


def test_workspace_paths_are_split_on_the_platform_separator(tmp_path):
    joined = os.pathsep.join([str(tmp_path / "a"), "", str(tmp_path / "b")])
    loaded = Settings(_env_file=None, data_dir=tmp_path, workspace_dirs=joined)
    assert loaded.workspace_paths == [tmp_path / "a", tmp_path / "b"]


def test_no_workspace_dirs_means_no_paths(tmp_path):
    assert Settings(_env_file=None, data_dir=tmp_path).workspace_paths == []


def test_provider_must_be_a_known_name(tmp_path):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, data_dir=tmp_path, provider="nonsense")


def test_temperature_and_limits_are_validated(tmp_path):
    for bad in ({"temperature": 3.5}, {"max_iterations": 0}, {"task_timeout": -1}):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, data_dir=tmp_path, **bad)


def test_provider_settings_come_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_PROVIDER", "anthropic")
    monkeypatch.setenv("NOVA_MODEL", "some-model")
    monkeypatch.setenv("NOVA_ANTHROPIC_API_KEY", "abc")
    loaded = Settings(_env_file=None, data_dir=tmp_path)
    assert loaded.provider == "anthropic"
    assert loaded.model == "some-model"
    assert loaded.anthropic_api_key is not None
    assert loaded.anthropic_api_key.get_secret_value() == "abc"
