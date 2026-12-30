"""Security and behaviour tests for configured-workspace filesystem tools."""
from __future__ import annotations

import os

import pytest

from aarohi.security.policy import Risk
from aarohi.tools.filesystem import (
    WorkspaceError,
    WorkspaceFilesystem,
    build_filesystem_registry,
)
from aarohi.tools.registry import ToolRegistry, ToolSpec, ToolValidationError


def test_workspace_root_is_created_and_listing_is_bounded(tmp_path):
    root = tmp_path / "new-workspace"
    filesystem = WorkspaceFilesystem(root)
    (root / "a.txt").write_text("hello", encoding="utf-8")
    (root / "folder").mkdir()

    assert filesystem.root == root.resolve()
    assert [item["name"] for item in filesystem.list_directory(limit=1)] == ["a.txt"]


@pytest.mark.parametrize("path", [
    "../outside.txt",
    "folder/../../outside.txt",
    r"C:\Windows\win.ini",
    r"C:relative.txt",
    r"\Windows\win.ini",
    r"\\server\share\file.txt",
    "safe.txt:secret",
    "folder//file.txt",
    "NUL",
    "folder/CON.txt",
    "trailing.",
    "trailing ",
])
def test_path_traversal_absolute_paths_and_ads_are_rejected(tmp_path, path):
    filesystem = WorkspaceFilesystem(tmp_path / "workspace")
    with pytest.raises(WorkspaceError):
        filesystem.resolve(path)


def test_root_is_allowed_only_for_directory_operations(tmp_path):
    filesystem = WorkspaceFilesystem(tmp_path / "workspace")
    assert filesystem.resolve(".", allow_root=True) == filesystem.root
    with pytest.raises(WorkspaceError):
        filesystem.resolve(".")


def test_symlink_escape_is_rejected(tmp_path):
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    link = workspace / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted on this Windows account")

    filesystem = WorkspaceFilesystem(workspace)
    with pytest.raises(WorkspaceError, match="links and junctions"):
        filesystem.read_file("escape/secret.txt")
    assert filesystem.list_directory() == []


def test_read_rejects_binary_and_oversized_files(tmp_path):
    filesystem = WorkspaceFilesystem(tmp_path / "workspace")
    (filesystem.root / "binary.dat").write_bytes(b"\xff\xfe")
    (filesystem.root / "large.txt").write_text("x" * 100, encoding="utf-8")

    with pytest.raises(WorkspaceError, match="UTF-8"):
        filesystem.read_file("binary.dat")
    with pytest.raises(WorkspaceError, match="read limit"):
        filesystem.read_file("large.txt", max_bytes=10)


def test_search_returns_bounded_relative_matches(tmp_path):
    filesystem = WorkspaceFilesystem(tmp_path / "workspace")
    (filesystem.root / "notes.txt").write_text("alpha\nbeta alpha\n", encoding="utf-8")
    (filesystem.root / "sub").mkdir()
    (filesystem.root / "sub" / "more.txt").write_text("ALPHA again", encoding="utf-8")

    results = filesystem.search_files("alpha", max_results=2)
    assert len(results) == 2
    assert all(not os.path.isabs(item["path"]) for item in results)
    assert all("alpha" in item["text"].casefold() for item in results)


def test_mutations_are_workspace_bounded_and_do_not_overwrite(tmp_path):
    filesystem = WorkspaceFilesystem(tmp_path / "workspace")
    assert filesystem.create_folder("reports") == "reports"
    assert filesystem.edit_file("reports/summary.txt", "draft") == "reports/summary.txt"
    assert filesystem.read_file("reports/summary.txt") == "draft"

    with pytest.raises(WorkspaceError, match="Editing existing files is disabled"):
        filesystem.edit_file("reports/summary.txt", "overwrite")
    with pytest.raises(WorkspaceError, match="already exists"):
        filesystem.move("reports/summary.txt", "reports/summary.txt")


def test_move_and_rename_reject_self_nesting_and_overwrite(tmp_path):
    filesystem = WorkspaceFilesystem(tmp_path / "workspace")
    filesystem.create_folder("one")
    filesystem.create_folder("one/child")
    with pytest.raises(WorkspaceError, match="inside itself"):
        filesystem.move("one", "one/child/one")
    with pytest.raises(WorkspaceError, match="valid Windows filename"):
        filesystem.rename("one", "../outside")


def test_delete_handler_is_always_denied(tmp_path):
    _, filesystem = build_filesystem_registry(tmp_path / "workspace")
    with pytest.raises(PermissionError, match="disabled"):
        filesystem.deny_delete("notes.txt")


def test_filesystem_registry_has_expected_risks_and_argument_contracts(tmp_path):
    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    specs = {spec.name: spec for spec in registry.list_tools()}

    assert len(specs) == 8
    assert specs["filesystem.read"].risk is Risk.READ
    assert specs["filesystem.create_folder"].risk is Risk.REVERSIBLE
    assert specs["filesystem.delete"].risk is Risk.DESTRUCTIVE
    with pytest.raises(ToolValidationError, match="Unknown tool argument"):
        specs["filesystem.read"].validate_arguments({"path": "a.txt", "encoding": "utf-8"})
    with pytest.raises(ToolValidationError, match="Missing required"):
        specs["filesystem.move"].validate_arguments({"source": "a.txt"})


def test_registry_rejects_invalid_contracts_and_non_specs():
    registry = ToolRegistry()
    with pytest.raises(ToolValidationError):
        ToolSpec("Shell.Run", "unsafe", Risk.READ, lambda: None)
    with pytest.raises(ToolValidationError):
        ToolSpec("filesystem.bad", "bad schema", Risk.READ, lambda: None, {"path": object})
    with pytest.raises(ToolValidationError):
        registry.register(object())


def test_registry_rejects_bool_for_integer_argument():
    spec = ToolSpec("test.limit", "Bounded integer", Risk.READ, lambda limit: limit,
                    {"limit": int}, frozenset({"limit"}))
    with pytest.raises(ToolValidationError, match="must be int"):
        spec.validate_arguments({"limit": True})



def test_tool_argument_schema_is_immutable_and_payload_is_bounded():
    schema = {"payload": dict}
    spec = ToolSpec("test.payload", "Payload validator", Risk.READ, lambda payload: payload,
                    schema, frozenset({"payload"}))
    schema["unexpected"] = str
    assert "unexpected" not in spec.argument_types
    with pytest.raises(ToolValidationError, match="64 KiB"):
        spec.validate_arguments({"payload": {"data": "x" * 70_000}})



def test_link_components_are_rejected_deterministically(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    link = workspace / "linked"
    link.mkdir()
    (link / "data.txt").write_text("private", encoding="utf-8")
    filesystem = WorkspaceFilesystem(workspace)
    original_is_symlink = type(link).is_symlink

    def simulated_link(path):
        return path == link or original_is_symlink(path)

    monkeypatch.setattr(type(link), "is_symlink", simulated_link)
    with pytest.raises(WorkspaceError, match="links and junctions"):
        filesystem.read_file("linked/data.txt")
