"""Filesystem checkpoints, postconditions and bounded compensation."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from aarohi.tools.filesystem import WorkspaceError, WorkspaceFilesystem


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65_536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _identity(path: Path) -> dict[str, Any]:
    stat = path.stat()
    result: dict[str, Any] = {
        "is_directory": path.is_dir(),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }
    if path.is_file():
        result["sha256"] = _digest(path)
    return result


def checkpoint(filesystem: WorkspaceFilesystem, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Capture the pre-state needed to compensate a supported mutation."""
    if tool == "filesystem.create_folder":
        target = filesystem.resolve(args["path"])
        if target.exists():
            raise WorkspaceError("Checkpoint path already exists")
        return {"kind": "create_folder", "path": args["path"], "existed": False}
    if tool in ("filesystem.move", "filesystem.rename"):
        source = args["source"]
        src = filesystem.resolve(source, must_exist=True)
        destination = (
            args["destination"] if tool == "filesystem.move"
            else (src.parent / args["new_name"]).relative_to(filesystem.root).as_posix()
        )
        dst = filesystem.resolve(destination)
        if dst.exists():
            raise WorkspaceError("Checkpoint destination already exists")
        return {
            "kind": "move", "source": source, "destination": destination,
            "identity": _identity(src),
        }
    if tool == "filesystem.edit":
        target = filesystem.resolve(args["path"])
        if target.exists():
            raise WorkspaceError("Checkpoint file already exists")
        return {
            "kind": "create_file", "path": args["path"], "existed": False,
            "content_sha256": hashlib.sha256(args["content"].encode("utf-8")).hexdigest(),
        }
    raise WorkspaceError(f"No checkpoint strategy for mutation tool: {tool}")


def capture_post_identity(
    filesystem: WorkspaceFilesystem, tool: str, args: dict[str, Any],
    saved_checkpoint: dict[str, Any],
) -> dict[str, Any]:
    """Persist ownership evidence after a handler reports success."""
    if saved_checkpoint["kind"] == "create_folder":
        target = filesystem.resolve(args["path"], must_exist=True)
        if not target.is_dir():
            raise WorkspaceError("Created path is not a directory")
        saved_checkpoint["created_identity"] = _identity(target)
    elif saved_checkpoint["kind"] == "create_file":
        target = filesystem.resolve(args["path"], must_exist=True)
        if not target.is_file():
            raise WorkspaceError("Created path is not a regular file")
        saved_checkpoint["created_identity"] = _identity(target)
    return saved_checkpoint


def verify(
    filesystem: WorkspaceFilesystem, tool: str, args: dict[str, Any], result: object,
    saved_checkpoint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify actual postconditions; absence or ambiguous ownership fails closed."""
    if tool == "filesystem.create_folder":
        target = filesystem.resolve(args["path"])
        expected = saved_checkpoint.get("created_identity") if saved_checkpoint else None
        ok = target.is_dir() and expected is not None and _identity(target) == expected
    elif tool in ("filesystem.move", "filesystem.rename"):
        source = filesystem.resolve(args["source"])
        destination_name = (
            saved_checkpoint["destination"] if saved_checkpoint
            else args["destination"] if tool == "filesystem.move"
            else (filesystem.resolve(str(Path(args["source"]).parent).replace("\\", "/"),
                                     allow_root=True) / args["new_name"]).relative_to(filesystem.root).as_posix()
        )
        destination = filesystem.resolve(destination_name)
        identity_ok = (
            destination.exists()
            and _identity(destination) == saved_checkpoint["identity"]
            if saved_checkpoint and saved_checkpoint.get("identity") else destination.exists()
        )
        ok = not source.exists() and destination.exists() and identity_ok
    elif tool == "filesystem.edit":
        target = filesystem.resolve(args["path"])
        expected = hashlib.sha256(args["content"].encode("utf-8")).hexdigest()
        created_identity = saved_checkpoint.get("created_identity") if saved_checkpoint else None
        ok = (
            target.is_file() and _digest(target) == expected
            and created_identity is not None and _identity(target) == created_identity
        )
    elif tool == "planning.capture_goal":
        ok = isinstance(result, dict) and result.get("captured") is True
    elif tool == "filesystem.list":
        ok = isinstance(result, list)
    elif tool in ("filesystem.read", "filesystem.search"):
        ok = isinstance(result, str if tool == "filesystem.read" else list)
    else:
        ok = result is not None
    return {"verified": bool(ok), "method": "postcondition", "tool": tool}


def rollback(
    filesystem: WorkspaceFilesystem, tool: str, args: dict[str, Any],
    saved_checkpoint: dict[str, Any],
) -> dict[str, Any]:
    """Compensate only when ownership evidence still matches the checkpoint."""
    kind = saved_checkpoint.get("kind")
    if kind == "create_folder":
        target = filesystem.resolve(saved_checkpoint["path"])
        expected = saved_checkpoint.get("created_identity")
        if target.exists():
            if not target.is_dir() or expected is None or _identity(target) != expected:
                raise WorkspaceError("Rollback refused: folder ownership cannot be established")
            target.rmdir()
    elif kind == "move":
        source = filesystem.resolve(saved_checkpoint["source"])
        destination = filesystem.resolve(saved_checkpoint["destination"])
        if source.exists():
            raise WorkspaceError("Rollback refused: original source path is occupied")
        if not destination.exists() or _identity(destination) != saved_checkpoint["identity"]:
            raise WorkspaceError("Rollback refused: moved item changed after checkpoint")
        destination.rename(source)
    elif kind == "create_file":
        target = filesystem.resolve(saved_checkpoint["path"])
        expected = saved_checkpoint.get("created_identity")
        if target.exists():
            if (
                not target.is_file() or expected is None
                or _identity(target) != expected
                or _digest(target) != saved_checkpoint["content_sha256"]
            ):
                raise WorkspaceError("Rollback refused: file ownership/content changed")
            target.unlink()
    else:
        raise WorkspaceError("No safe rollback strategy exists for this checkpoint")
    return {"rolled_back": True, "checkpoint_kind": kind, "tool": tool}
