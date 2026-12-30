"""Tests for WealthCodeX CLI commands."""
from __future__ import annotations

import json

from aarohi.cli import main
from aarohi.database import initialise


def test_cli_wealthcodex_discover(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "cli_wcx.db"
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_DATABASE_PATH", str(db_path))
    initialise(db_path)

    code = main(["wealthcodex", "discover", "--category", "gaming", "--limit", "2"])
    assert code == 0
    captured = capsys.readouterr().out
    # Find the JSON object
    json_start = captured.find("{")
    data = json.loads(captured[json_start:])
    assert data["data_mode"] == "mock_demo"
    assert data["is_mock"] is True
    assert len(data["topics"]) == 2
    assert data["topics"][0]["category"] == "gaming"
    assert "notice" in data


def test_cli_wealthcodex_alias_and_full_workflow(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "cli_wcx_alias.db"
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_DATABASE_PATH", str(db_path))
    initialise(db_path)

    # 1. Discover using 'wcx' alias
    assert main(["wcx", "discover", "--limit", "1"]) == 0
    captured = capsys.readouterr().out
    topic_data = json.loads(captured[captured.find("{"):])
    assert topic_data["is_mock"] is True
    topic_id = topic_data["topics"][0]["id"]

    # 2. Research
    assert main(["wcx", "research", topic_id]) == 0
    captured = capsys.readouterr().out
    res_data = json.loads(captured[captured.find("{"):])
    assert res_data["topic_id"] == topic_id
    assert len(res_data["sources"]) >= 1
    assert res_data["is_mock"] is True
    assert "notice" in res_data

    # 3. Script
    assert main(["wcx", "script", topic_id]) == 0
    captured = capsys.readouterr().out
    script_data = json.loads(captured[captured.find("{"):])
    assert script_data["script"]["topic_id"] == topic_id
    assert script_data["script"]["status"] == "demo_approved"
    assert script_data["is_mock"] is True
    assert script_data["production_eligible"] is False

    # 4. Inspect
    assert main(["wcx", "inspect", topic_id]) == 0
    captured = capsys.readouterr().out
    inspect_data = json.loads(captured[captured.find("{"):])
    assert inspect_data["can_produce_media"] is False
    assert inspect_data["production_eligible"] is False
    assert inspect_data["is_mock"] is True

    # 5. Daily dry-run
    assert main(["wcx", "daily", "--dry-run"]) == 0
    captured = capsys.readouterr().out
    daily_data = json.loads(captured[captured.find("{"):])
    assert daily_data["dry_run"] is True
    assert daily_data["quality_gate_passed"] is True
    assert daily_data["production_eligible"] is False
    assert daily_data["can_produce_media"] is False
    assert daily_data["is_mock"] is True
