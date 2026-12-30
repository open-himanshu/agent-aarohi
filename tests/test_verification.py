"""Checkpoint verification and narrowly scoped rollback tests."""
import pytest

from aarohi.agent.verification import capture_post_identity, checkpoint, rollback, verify
from aarohi.tools.filesystem import WorkspaceFilesystem


def test_new_file_checkpoint_verification_and_rollback(tmp_path):
    fs = WorkspaceFilesystem(tmp_path / "workspace")
    args = {"path":"notes.txt","content":"original"}
    saved = checkpoint(fs, "filesystem.edit", args)
    fs.edit_file(**args)
    saved = capture_post_identity(fs, "filesystem.edit", args, saved)
    assert verify(fs, "filesystem.edit", args, "notes.txt", saved)["verified"]
    assert rollback(fs, "filesystem.edit", args, saved)["rolled_back"]
    assert not (fs.root / "notes.txt").exists()


def test_rollback_refuses_to_remove_modified_file(tmp_path):
    fs = WorkspaceFilesystem(tmp_path / "workspace")
    args = {"path":"notes.txt","content":"original"}
    saved = checkpoint(fs, "filesystem.edit", args)
    fs.edit_file(**args)
    saved = capture_post_identity(fs, "filesystem.edit", args, saved)
    (fs.root / "notes.txt").write_text("changed", encoding="utf-8")
    with pytest.raises(Exception, match="ownership/content changed"):
        rollback(fs, "filesystem.edit", args, saved)


def test_move_checkpoint_verifies_and_rolls_back(tmp_path):
    fs = WorkspaceFilesystem(tmp_path / "workspace")
    (fs.root / "before.txt").write_text("content", encoding="utf-8")
    args = {"source":"before.txt","destination":"after.txt"}
    saved = checkpoint(fs, "filesystem.move", args)
    fs.move(**args)
    assert verify(fs, "filesystem.move", args, "after.txt", saved)["verified"]
    rollback(fs, "filesystem.move", args, saved)
    assert (fs.root / "before.txt").read_text(encoding="utf-8") == "content"
    assert not (fs.root / "after.txt").exists()


def test_folder_checkpoint_only_removes_empty_created_directory(tmp_path):
    fs = WorkspaceFilesystem(tmp_path / "workspace")
    args = {"path":"empty"}
    saved = checkpoint(fs, "filesystem.create_folder", args)
    fs.create_folder(**args)
    saved = capture_post_identity(fs, "filesystem.create_folder", args, saved)
    assert rollback(fs, "filesystem.create_folder", args, saved)["rolled_back"]
    assert not (fs.root / "empty").exists()
