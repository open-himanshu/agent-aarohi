"""Bounded filesystem tools confined to one configured workspace.

All paths are workspace-relative. Symbolic links and Windows junctions are
rejected rather than followed, which keeps path checks deterministic.
"""
from __future__ import annotations

import os
import re
from pathlib import Path, PureWindowsPath

from aarohi.security.policy import Risk
from aarohi.tools.registry import ToolRegistry, ToolSpec


class WorkspaceError(ValueError):
    """Raised when a filesystem operation is outside its safe contract."""


class WorkspaceFilesystem:
    """Filesystem operations rooted at a single configured directory."""

    MAX_READ_BYTES = 1_000_000
    MAX_EDIT_BYTES = 1_000_000
    MAX_SEARCH_FILES = 5_000
    MAX_SEARCH_RESULTS = 100

    def __init__(self, workspace: str | Path):
        configured = Path(workspace).expanduser()
        configured.mkdir(parents=True, exist_ok=True)
        self.root = configured.resolve(strict=True)
        if not self.root.is_dir():
            raise WorkspaceError("Configured workspace must be a directory")

    def _relative(self, raw: object, *, allow_root: bool = False) -> Path:
        if not isinstance(raw, str) or not raw or len(raw) > 1024:
            raise WorkspaceError("Path must be a non-empty workspace-relative string")
        windows_path = PureWindowsPath(raw)
        if windows_path.is_absolute() or windows_path.root or windows_path.drive or raw.startswith(("\\\\", "//")):
            raise WorkspaceError("Absolute and drive-qualified paths are not allowed")
        parts = re.split(r"[\\/]", raw)
        if any(part in ("..", "") for part in parts):
            raise WorkspaceError("Path traversal and empty path components are not allowed")
        if any(":" in part for part in parts):
            raise WorkspaceError("Drive syntax and alternate data streams are not allowed")
        if raw == "." and allow_root:
            return Path(".")
        if any(part == "." for part in parts):
            raise WorkspaceError("Dot path components are not allowed")
        reserved = {"con", "prn", "aux", "nul"}
        reserved.update(f"com{number}" for number in range(1, 10))
        reserved.update(f"lpt{number}" for number in range(1, 10))
        reserved.update({f"com{suffix}" for suffix in ("¹", "²", "³")})
        reserved.update({f"lpt{suffix}" for suffix in ("¹", "²", "³")})
        for part in parts:
            if len(part) > 255 or part.endswith((".", " ")) or re.search(r'[<>"|?*]', part):
                raise WorkspaceError("Path contains an invalid Windows filename component")
            if part.split(".", 1)[0].casefold() in reserved:
                raise WorkspaceError("Reserved Windows device names are not allowed")
        return Path(*parts)

    def validate_path_argument(self, raw: object, *, allow_root: bool = True) -> bool:
        """Check workspace-relative path syntax without requiring the target to exist."""
        if not isinstance(raw, str) or raw.strip().casefold() in {"str", "string", "path", "<path>"}:
            return False
        try:
            self._relative(raw, allow_root=allow_root)
        except WorkspaceError:
            return False
        return True

    def _check_no_links(self, target: Path) -> None:
        current = self.root
        relative = target.relative_to(self.root)
        for part in relative.parts:
            current = current / part
            if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
                raise WorkspaceError("Symbolic links and junctions are not permitted in workspace paths")

    def resolve(self, raw: object, *, allow_root: bool = False, must_exist: bool = False) -> Path:
        relative = self._relative(raw, allow_root=allow_root)
        candidate = self.root if relative == Path(".") else self.root / relative
        self._check_no_links(candidate)
        resolved = candidate.resolve(strict=must_exist)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise WorkspaceError("Resolved path escapes the configured workspace") from exc
        return resolved

    def list_directory(self, path: str = ".", limit: int = 100) -> list[dict[str, object]]:
        if not 1 <= limit <= 500:
            raise WorkspaceError("limit must be between 1 and 500")
        directory = self.resolve(path, allow_root=True, must_exist=True)
        if not directory.is_dir():
            raise WorkspaceError("Path is not a directory")
        entries: list[dict[str, object]] = []
        with os.scandir(directory) as iterator:
            for item in iterator:
                candidate = Path(item.path)
                if item.is_symlink() or (
                    hasattr(candidate, "is_junction") and candidate.is_junction()
                ):
                    continue
                is_directory = item.is_dir(follow_symlinks=False)
                is_file = item.is_file(follow_symlinks=False)
                entries.append({
                    "name": item.name,
                    "type": "directory" if is_directory else "file",
                    "size": item.stat(follow_symlinks=False).st_size if is_file else None,
                })
                if len(entries) >= limit:
                    break
        return entries

    @staticmethod
    def _read_bounded_text(target: Path, max_bytes: int) -> str:
        try:
            with target.open("rb") as handle:
                content = handle.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise WorkspaceError("File exceeds the configured read limit")
            return content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("Only UTF-8 text files can be read") from exc

    def read_file(self, path: str, max_bytes: int = 100_000) -> str:
        if not 1 <= max_bytes <= self.MAX_READ_BYTES:
            raise WorkspaceError(f"max_bytes must be between 1 and {self.MAX_READ_BYTES}")
        target = self.resolve(path, must_exist=True)
        if not target.is_file():
            raise WorkspaceError("Path is not a regular file")
        return self._read_bounded_text(target, max_bytes)

    def search_files(
        self, query: str, path: str = ".", max_results: int = 25,
    ) -> list[dict[str, object]]:
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            raise WorkspaceError("query must contain 1 to 500 characters")
        if not 1 <= max_results <= self.MAX_SEARCH_RESULTS:
            raise WorkspaceError(f"max_results must be between 1 and {self.MAX_SEARCH_RESULTS}")
        start = self.resolve(path, allow_root=True, must_exist=True)
        if not start.is_dir():
            raise WorkspaceError("Search root must be a directory")
        results: list[dict[str, object]] = []
        scanned = 0
        needle = query.casefold()
        for current, directories, filenames in os.walk(start, followlinks=False):
            current_path = Path(current)
            safe_directories = []
            for name in directories:
                candidate = current_path / name
                if candidate.is_symlink() or (hasattr(candidate, "is_junction") and candidate.is_junction()):
                    continue
                try:
                    self.resolve(candidate.relative_to(self.root).as_posix(), must_exist=True)
                except (WorkspaceError, ValueError):
                    continue
                safe_directories.append(name)
            directories[:] = safe_directories
            for filename in filenames:
                scanned += 1
                if scanned > self.MAX_SEARCH_FILES:
                    return results
                candidate = current_path / filename
                if candidate.is_symlink() or (hasattr(candidate, "is_junction") and candidate.is_junction()):
                    continue
                try:
                    safe_file = self.resolve(candidate.relative_to(self.root).as_posix(), must_exist=True)
                    if not safe_file.is_file():
                        continue
                    content = self._read_bounded_text(safe_file, self.MAX_READ_BYTES)
                except (OSError, UnicodeDecodeError, WorkspaceError, ValueError):
                    continue
                for line_number, line in enumerate(content.splitlines(), 1):
                    if needle in line.casefold():
                        results.append({
                            "path": safe_file.relative_to(self.root).as_posix(),
                            "line": line_number,
                            "text": line[:1000],
                        })
                        if len(results) >= max_results:
                            return results
        return results

    def create_folder(self, path: str) -> str:
        target = self.resolve(path)
        if target.exists():
            raise WorkspaceError("Destination already exists")
        if not target.parent.is_dir():
            raise WorkspaceError("Parent directory must already exist")
        target.mkdir()
        return target.relative_to(self.root).as_posix()

    def move(self, source: str, destination: str) -> str:
        src = self.resolve(source, must_exist=True)
        dst = self.resolve(destination)
        if src == self.root:
            raise WorkspaceError("The workspace root cannot be moved")
        if dst.exists():
            raise WorkspaceError("Destination already exists; overwrites are not allowed")
        if not dst.parent.is_dir():
            raise WorkspaceError("Destination parent directory must already exist")
        if src.is_dir():
            try:
                dst.relative_to(src)
            except ValueError:
                pass
            else:
                raise WorkspaceError("A directory cannot be moved inside itself")
        src.rename(dst)
        return dst.relative_to(self.root).as_posix()

    def rename(self, source: str, new_name: str) -> str:
        if (
            not isinstance(new_name, str) or not new_name or len(new_name) > 255
            or new_name in (".", "..") or re.search(r'[<>:"/\\|?*]', new_name)
            or new_name.endswith((".", " "))
        ):
            raise WorkspaceError("new_name must be a single valid Windows filename")
        self._relative(new_name)
        src = self.resolve(source, must_exist=True)
        if src == self.root:
            raise WorkspaceError("The workspace root cannot be renamed")
        return self.move(
            src.relative_to(self.root).as_posix(),
            (src.parent / new_name).relative_to(self.root).as_posix(),
        )

    def edit_file(self, path: str, content: str) -> str:
        """Create a new UTF-8 file; replacement is deferred until checkpoints exist."""
        if not isinstance(content, str) or len(content.encode("utf-8")) > self.MAX_EDIT_BYTES:
            raise WorkspaceError(f"content must be UTF-8 text no larger than {self.MAX_EDIT_BYTES} bytes")
        target = self.resolve(path)
        if target.exists():
            raise WorkspaceError("Editing existing files is disabled until checkpoint recovery is implemented")
        if not target.parent.is_dir():
            raise WorkspaceError("Parent directory must already exist")
        try:
            with target.open("x", encoding="utf-8", newline="") as handle:
                handle.write(content)
        except FileExistsError as exc:
            raise WorkspaceError("Destination already exists") from exc
        return target.relative_to(self.root).as_posix()

    @staticmethod
    def deny_delete(path: str) -> None:
        del path
        raise PermissionError("Destructive filesystem deletion is disabled")


def build_filesystem_registry(workspace: str | Path) -> tuple[ToolRegistry, WorkspaceFilesystem]:
    """Create the initial filesystem tool allow-list for one configured workspace."""
    filesystem = WorkspaceFilesystem(workspace)
    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.list", "List entries in a workspace directory", Risk.READ,
        filesystem.list_directory, {"path": str, "limit": int},
        argument_descriptions={
            "path": "Workspace-relative directory. Use '.' for the configured workspace root; never use an absolute path.",
            "limit": "Maximum entries to return, from 1 to 500.",
        },
        argument_defaults={"path": ".", "limit": 100},
        argument_validators={"path": filesystem.validate_path_argument},
        capabilities=frozenset({
            "list files", "inspect workspace", "browse folders", "list directories", "workspace inventory",
            "files dikhao", "folder dikhao", "workspace ki files", "list karo",
        }),
    ))
    registry.register(ToolSpec(
        "filesystem.read", "Read a bounded UTF-8 text file", Risk.READ,
        filesystem.read_file, {"path": str, "max_bytes": int}, frozenset({"path"}),
        argument_descriptions={
            "path": "Existing workspace-relative UTF-8 file path; no absolute paths or '..'.",
            "max_bytes": "Maximum bytes to read, from 1 to 1000000.",
        },
        argument_defaults={"max_bytes": 100000},
        argument_validators={"path": lambda value: filesystem.validate_path_argument(value, allow_root=False)},
        capabilities=frozenset({
            "read file", "open text file", "view file contents", "inspect text",
            "file padho", "file padh", "file kholo", "content dikhao", "padh kar batao",
        }),
    ))
    registry.register(ToolSpec(
        "filesystem.search", "Search bounded UTF-8 text files", Risk.READ,
        filesystem.search_files, {"query": str, "path": str, "max_results": int},
        frozenset({"query"}),
        argument_descriptions={
            "query": "Text to find inside UTF-8 files.",
            "path": "Workspace-relative directory to search. Defaults to '.' (workspace root).",
            "max_results": "Maximum matches to return, from 1 to 100.",
        },
        argument_defaults={"path": ".", "max_results": 25},
        argument_validators={"path": filesystem.validate_path_argument},
        capabilities=frozenset({
            "search files", "find text", "find files", "look up text", "query workspace",
            "dhoondo", "text khojo", "search karo", "find karo",
        }),
    ))
    registry.register(ToolSpec(
        "filesystem.create_folder", "Create one workspace folder", Risk.REVERSIBLE,
        filesystem.create_folder, {"path": str}, frozenset({"path"}),
        argument_descriptions={"path": "New workspace-relative folder path; parent must already exist."},
        argument_validators={"path": lambda value: filesystem.validate_path_argument(value, allow_root=False)},
        capabilities=frozenset({"create folder", "make directory", "new folder", "folder banao", "directory banao", "naya folder"}),
    ))
    registry.register(ToolSpec(
        "filesystem.move", "Move a workspace item without overwriting", Risk.REVERSIBLE,
        filesystem.move, {"source": str, "destination": str},
        frozenset({"source", "destination"}),
        argument_descriptions={
            "source": "Existing workspace-relative file or directory.",
            "destination": "New workspace-relative destination; it must not already exist.",
        },
        argument_validators={
            "source": lambda value: filesystem.validate_path_argument(value, allow_root=False),
            "destination": lambda value: filesystem.validate_path_argument(value, allow_root=False),
        },
        capabilities=frozenset({"move file", "move folder", "relocate item", "file shift karo", "move karo", "file le jao"}),
    ))
    registry.register(ToolSpec(
        "filesystem.rename", "Rename a workspace item without overwriting", Risk.REVERSIBLE,
        filesystem.rename, {"source": str, "new_name": str},
        frozenset({"source", "new_name"}),
        argument_descriptions={
            "source": "Existing workspace-relative file or directory.",
            "new_name": "New single filename without directory separators.",
        },
        argument_validators={"source": lambda value: filesystem.validate_path_argument(value, allow_root=False)},
        capabilities=frozenset({"rename file", "rename folder", "change filename", "naam badlo", "rename karo", "filename badlo"}),
    ))
    registry.register(ToolSpec(
        "filesystem.edit", "Create a new UTF-8 file; existing-file edits are disabled", Risk.REVERSIBLE,
        filesystem.edit_file, {"path": str, "content": str}, frozenset({"path", "content"}),
        argument_descriptions={
            "path": "New workspace-relative UTF-8 file path; existing files cannot be overwritten.",
            "content": "Text content to write; maximum 1 MB.",
        },
        argument_validators={"path": lambda value: filesystem.validate_path_argument(value, allow_root=False)},
        capabilities=frozenset({"create text file", "write file", "draft file", "file likho", "text file banao", "content likho"}),
    ))
    registry.register(ToolSpec(
        "filesystem.delete", "Disabled destructive delete operation", Risk.DESTRUCTIVE,
        filesystem.deny_delete, {"path": str}, frozenset({"path"}),
        argument_descriptions={"path": "Workspace-relative target. This tool is disabled by policy."},
        argument_validators={"path": lambda value: filesystem.validate_path_argument(value, allow_root=False)},
        capabilities=frozenset({"delete file", "remove file"}),
    ))
    return registry, filesystem

