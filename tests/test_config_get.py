#!/usr/bin/env python3

# File: tests/test_config_get.py
# Author: Hadi Cahyadi <cumulus13@gmail.com>
# Date: 2026-02-25
# Description: Tests for config-get package.
# License: MIT

"""
Tests for config-get package.
"""

from __future__ import annotations

import json
import os
import sys
import textwrap
from pathlib import Path

import pytest

from config_get import ConfigGet, get_config_file
from config_get.core import _build_search_paths, _parse_config, _parse_env, _parse_ini, _parse_json


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def tmp_env(tmp_path: Path) -> Path:
    p = tmp_path / ".env"
    p.write_text(
        textwrap.dedent("""\
            # Comment line
            DB_HOST=localhost
            DB_PORT=5432
            SECRET_KEY="my-secret"
            EMPTY_VAL=
        """),
        encoding="utf-8",
    )
    return p


@pytest.fixture()
def tmp_ini(tmp_path: Path) -> Path:
    p = tmp_path / "app.ini"
    p.write_text(
        textwrap.dedent("""\
            [database]
            host = localhost
            port = 5432

            [server]
            host = 0.0.0.0
            port = 8080
        """),
        encoding="utf-8",
    )
    return p


@pytest.fixture()
def tmp_json(tmp_path: Path) -> Path:
    data = {"database": {"host": "localhost", "port": 5432}, "debug": True}
    p = tmp_path / "config.json"
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p


@pytest.fixture()
def tmp_toml(tmp_path: Path) -> Path:
    p = tmp_path / "config.toml"
    p.write_text(
        textwrap.dedent("""\
            [database]
            host = "localhost"
            port = 5432

            [server]
            debug = true
        """),
        encoding="utf-8",
    )
    return p


@pytest.fixture()
def tmp_yaml(tmp_path: Path) -> Path:
    p = tmp_path / "config.yml"
    p.write_text(
        textwrap.dedent("""\
            database:
              host: localhost
              port: 5432
            debug: true
        """),
        encoding="utf-8",
    )
    return p


# ---------------------------------------------------------------------------
# _parse_env
# ---------------------------------------------------------------------------

class TestParseEnv:
    def test_basic_key_values(self, tmp_env: Path):
        data = _parse_env(tmp_env)
        assert data["DB_HOST"] == "localhost"
        assert data["DB_PORT"] == "5432"

    def test_strips_quotes(self, tmp_env: Path):
        data = _parse_env(tmp_env)
        assert data["SECRET_KEY"] == "my-secret"

    def test_empty_value(self, tmp_env: Path):
        data = _parse_env(tmp_env)
        assert data["EMPTY_VAL"] == ""

    def test_comments_ignored(self, tmp_env: Path):
        data = _parse_env(tmp_env)
        assert all(not k.startswith("#") for k in data)


# ---------------------------------------------------------------------------
# _parse_ini
# ---------------------------------------------------------------------------

class TestParseIni:
    def test_sections(self, tmp_ini: Path):
        data = _parse_ini(tmp_ini)
        assert "database" in data
        assert "server" in data

    def test_values(self, tmp_ini: Path):
        data = _parse_ini(tmp_ini)
        assert data["database"]["host"] == "localhost"
        assert data["server"]["port"] == "8080"


# ---------------------------------------------------------------------------
# _parse_json
# ---------------------------------------------------------------------------

class TestParseJson:
    def test_nested(self, tmp_json: Path):
        data = _parse_json(tmp_json)
        assert data["database"]["host"] == "localhost"
        assert data["debug"] is True


# ---------------------------------------------------------------------------
# ConfigGet – from_file
# ---------------------------------------------------------------------------

class TestConfigGetFromFile:
    def test_load_env(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        assert cfg["DB_HOST"] == "localhost"
        assert cfg.path == tmp_env

    def test_load_ini(self, tmp_ini: Path):
        cfg = ConfigGet.from_file(tmp_ini)
        assert cfg.get("database", "host") == "localhost"

    def test_load_json(self, tmp_json: Path):
        cfg = ConfigGet.from_file(tmp_json)
        assert cfg.get("database", "host") == "localhost"
        assert cfg.get("debug") is True

    def test_missing_file_raises(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError):
            ConfigGet.from_file(tmp_path / "nonexistent.env")

    def test_unsupported_extension(self, tmp_path: Path):
        p = tmp_path / "config.xyz"
        p.write_text("key=value")
        with pytest.raises(ValueError, match="Unsupported"):
            ConfigGet.from_file(p)


# ---------------------------------------------------------------------------
# ConfigGet – TOML (optional)
# ---------------------------------------------------------------------------

class TestConfigGetToml:
    def test_load_toml(self, tmp_toml: Path):
        try:
            cfg = ConfigGet.from_file(tmp_toml)
        except ImportError:
            pytest.skip("toml/tomllib not available")
        assert cfg.get("database", "host") == "localhost"
        assert cfg.get("server", "debug") is True


# ---------------------------------------------------------------------------
# ConfigGet – YAML (optional)
# ---------------------------------------------------------------------------

class TestConfigGetYaml:
    def test_load_yaml(self, tmp_yaml: Path):
        try:
            cfg = ConfigGet.from_file(tmp_yaml)
        except ImportError:
            pytest.skip("pyyaml not available")
        assert cfg.get("database", "host") == "localhost"
        assert cfg.get("debug") is True


# ---------------------------------------------------------------------------
# ConfigGet – dict-like interface
# ---------------------------------------------------------------------------

class TestDictInterface:
    def test_contains(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        assert "DB_HOST" in cfg
        assert "NONEXISTENT" not in cfg

    def test_getitem_missing_raises(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        with pytest.raises(KeyError):
            _ = cfg["NONEXISTENT"]

    def test_len(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        assert len(cfg) > 0

    def test_iter(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        keys = list(cfg)
        assert "DB_HOST" in keys

    def test_all(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        d = cfg.all()
        assert isinstance(d, dict)

    def test_get_fallback(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        assert cfg.get("NONEXISTENT", fallback="default") == "default"

    def test_get_section(self, tmp_ini: Path):
        cfg = ConfigGet.from_file(tmp_ini)
        section = cfg.get_section("database")
        assert section["host"] == "localhost"

    def test_context_manager(self, tmp_env: Path):
        with ConfigGet.from_file(tmp_env) as cfg:
            assert cfg["DB_HOST"] == "localhost"


# ---------------------------------------------------------------------------
# ConfigGet – reload
# ---------------------------------------------------------------------------

class TestReload:
    def test_reload_reflects_changes(self, tmp_env: Path):
        cfg = ConfigGet.from_file(tmp_env)
        original = cfg["DB_HOST"]
        tmp_env.write_text("DB_HOST=newhost\n", encoding="utf-8")
        cfg.reload()
        assert cfg["DB_HOST"] == "newhost"
        assert cfg["DB_HOST"] != original


# ---------------------------------------------------------------------------
# search_paths
# ---------------------------------------------------------------------------

class TestSearchPaths:
    def test_returns_list(self):
        paths = ConfigGet.search_paths("myapp", "myapp")
        assert isinstance(paths, list)
        assert len(paths) > 0

    def test_no_duplicates(self):
        paths = ConfigGet.search_paths("myapp", "myapp")
        assert len(paths) == len(set(paths))


# ---------------------------------------------------------------------------
# get_config_file (module-level helper)
# ---------------------------------------------------------------------------

class TestGetConfigFile:
    def test_returns_none_when_missing(self, monkeypatch, tmp_path):
        # Point home/appdata to an empty tmp dir so no real configs interfere
        monkeypatch.setenv("HOME", str(tmp_path))
        if sys.platform == "win32":
            monkeypatch.setenv("APPDATA", str(tmp_path))
            monkeypatch.setenv("USERPROFILE", str(tmp_path))
        result = get_config_file("nonexistent_app_xyz", "nonexistent_app_xyz")
        assert result is None

    def test_create_flag(self, monkeypatch, tmp_path):
        if sys.platform == "win32":
            monkeypatch.setenv("APPDATA", str(tmp_path))
            monkeypatch.setenv("USERPROFILE", str(tmp_path))
        else:
            monkeypatch.setenv("HOME", str(tmp_path))
        result = get_config_file("nonexistent_app_xyz", "nonexistent_app_xyz", create=True)
        assert result is not None
        assert result.is_file()
