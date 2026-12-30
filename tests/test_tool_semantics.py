"""Semantic tool argument metadata and validation tests."""
import pytest

from aarohi.security.policy import Risk
from aarohi.tools.filesystem import build_filesystem_registry
from aarohi.tools.registry import ToolSpec, ToolValidationError


def test_optional_tool_arguments_receive_declared_defaults(tmp_path):
    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    list_tool = registry.get("filesystem.list")
    search_tool = registry.get("filesystem.search")
    read_tool = registry.get("filesystem.read")

    assert list_tool.validate_arguments({}) == {"path": ".", "limit": 100}
    assert search_tool.validate_arguments({"query": "alpha"}) == {
        "query": "alpha", "path": ".", "max_results": 25
    }
    assert read_tool.validate_arguments({"path": "notes.txt"}) == {
        "path": "notes.txt", "max_bytes": 100000
    }


@pytest.mark.parametrize("bad_path", ["str", "string", "path", "../outside", r"C:\Windows\win.ini"])
def test_filesystem_tool_semantic_path_validation_rejects_placeholders_and_escape(tmp_path, bad_path):
    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    with pytest.raises(ToolValidationError, match="semantic validation"):
        registry.get("filesystem.list").validate_arguments({"path": bad_path})


def test_filesystem_tool_catalogue_explains_root_path_and_defaults(tmp_path):
    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    tool = registry.get("filesystem.list")
    assert "Use '.'" in tool.argument_descriptions["path"]
    assert tool.argument_defaults["path"] == "."


def test_tool_spec_rejects_default_for_required_argument():
    with pytest.raises(ToolValidationError, match="optional arguments"):
        ToolSpec(
            "test.default", "Test default", Risk.READ, lambda path: path,
            {"path": str}, frozenset({"path"}), argument_defaults={"path": "."},
        )


def test_tool_spec_applies_semantic_validator_and_rejects_false():
    spec = ToolSpec(
        "test.relative", "Relative path", Risk.READ, lambda path: path,
        {"path": str}, frozenset({"path"}),
        argument_validators={"path": lambda value: not value.startswith("..")},
    )
    assert spec.validate_arguments({"path": "reports"}) == {"path": "reports"}
    with pytest.raises(ToolValidationError, match="semantic validation"):
        spec.validate_arguments({"path": "../outside"})


def test_tool_discovery_matches_capabilities_and_excludes_destructive_tools(tmp_path):
    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    matches = registry.discover("List files in the configured workspace")
    assert matches
    assert matches[0]["name"] == "filesystem.list"
    assert all(item["risk"] != "destructive" for item in matches)
    assert registry.discover("Book a flight to London") == []


@pytest.mark.parametrize("goal,expected_tool", [
    ("workspace ki files list karo", "filesystem.list"),
    ("notes.txt padh kar batao", "filesystem.read"),
    ("reports folder banao", "filesystem.create_folder"),
])
def test_tool_discovery_supports_roman_hinglish(goal, expected_tool, tmp_path):
    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    matches = registry.discover(goal)
    assert matches
    assert expected_tool in {item["name"] for item in matches}


def test_tool_capability_metadata_must_be_a_bounded_frozenset():
    with pytest.raises(ToolValidationError, match="capabilities"):
        ToolSpec(
            "test.capability", "Capability test", Risk.READ, lambda: None,
            capabilities={"list files"},
        )
