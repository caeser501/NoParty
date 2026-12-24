"""Tests for config.json launch defaults in jparty.main."""

from __future__ import annotations

import json
from pathlib import Path

from jparty import main as main_mod
from jparty.constants import PORT


def write_cfg(tmp_path: Path, data) -> Path:
    p = tmp_path / "config.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_load_config_resolves_relative_session_and_all_keys(tmp_path):
    cfg = write_cfg(
        tmp_path,
        {
            "session": "sessions/demo",
            "port": 9001,
            "public_url": "https://noparty.example",
            "single_screen": True,
            "no_audio_check": True,
            "auto_start_tunnel": True,
        },
    )
    out = main_mod.load_config(cfg)
    assert out["session"] == str((tmp_path / "sessions/demo").resolve())
    assert out["port"] == 9001
    assert out["public_url"] == "https://noparty.example"
    assert out["single_screen"] is True
    assert out["no_audio_check"] is True
    assert out["auto_start_tunnel"] is True


def test_load_config_accepts_hyphenated_keys_and_ignores_bad_values(tmp_path):
    cfg = write_cfg(
        tmp_path,
        {
            "session": "s",
            "public-url": "https://x.example",
            "port": True,
            "single-screen": "yes",
            "no-audio-check": True,
        },
    )
    out = main_mod.load_config(cfg)
    assert out["session"] == str((tmp_path / "s").resolve())
    assert out["public_url"] == "https://x.example"
    assert "port" not in out
    assert "single_screen" not in out
    assert out["no_audio_check"] is True


def test_load_config_missing_or_invalid_file_returns_empty(tmp_path):
    assert main_mod.load_config(tmp_path / "missing.json") == {}
    bad = tmp_path / "config.json"
    bad.write_text("{not json", encoding="utf-8")
    assert main_mod.load_config(bad) == {}
    bad.write_text("[1, 2]", encoding="utf-8")
    assert main_mod.load_config(bad) == {}


def test_parse_args_config_defaults_and_cli_override(monkeypatch):
    monkeypatch.setattr(
        main_mod,
        "load_config",
        lambda: {
            "session": "/cfg/session",
            "port": 9100,
            "public_url": "https://tunnel.example",
            "single_screen": True,
            "no_audio_check": True,
        },
    )
    args = main_mod.parse_args([])
    assert args.session == "/cfg/session"
    assert args.port == 9100
    assert args.public_url == "https://tunnel.example"
    assert args.single_screen is True
    assert args.no_audio_check is True
    assert args.auto_start_tunnel is False

    args = main_mod.parse_args(
        ["--session", "/cli/session", "--port", "9200", "--public-url", "https://cli.example"]
    )
    assert args.session == "/cli/session"
    assert args.port == 9200
    assert args.public_url == "https://cli.example"


def test_parse_args_fallbacks_without_config(monkeypatch):
    monkeypatch.setattr(main_mod, "load_config", lambda: {})
    args = main_mod.parse_args([])
    assert args.session is None
    assert args.port == PORT
    assert args.public_url is None
    assert args.single_screen is False
    assert args.no_audio_check is False
    assert args.auto_start_tunnel is False
