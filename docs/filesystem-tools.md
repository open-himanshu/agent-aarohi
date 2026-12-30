# Configured-workspace filesystem tools

Phase 1B.3 introduces the first application-registered filesystem tools. They are not a general shell and do not grant access to the user's entire computer.

## Workspace boundary

- The default workspace is `AAROHI_HOME/workspace`.
- `AAROHI_WORKSPACE` may explicitly select a different root. Relative values are resolved beneath `AAROHI_HOME`.
- Tool paths must be relative to that root. Drive-qualified, rooted, UNC, parent-traversal, alternate-data-stream, reserved Windows device-name and invalid filename components are rejected.
- Existing symbolic links and Windows junctions in traversed paths are rejected. Directory listing/search also skip links.
- Resolved paths are checked for containment before access.
- This is application-level path confinement, not an OS sandbox. It does not eliminate time-of-check/time-of-use races from another process concurrently changing the workspace. Use normal Windows account ACLs and do not share a writable workspace with untrusted processes.

## Initial tools

| Tool | Risk | Behaviour |
|---|---|---|
| `filesystem.list` | READ | Lists at most 500 directory entries |
| `filesystem.read` | READ | Reads UTF-8 text, bounded to 1 MB |
| `filesystem.search` | READ | Searches at most 5,000 files and returns at most 100 matches |
| `filesystem.create_folder` | REVERSIBLE | Creates one directory; parent must exist |
| `filesystem.move` | REVERSIBLE | Moves without overwriting; destination parent must exist |
| `filesystem.rename` | REVERSIBLE | Renames without overwriting |
| `filesystem.edit` | REVERSIBLE | Currently creates a new UTF-8 file only; cannot overwrite an existing file |
| `filesystem.delete` | DESTRUCTIVE | Registered for explicit policy visibility, but handler always denies deletion |

Every tool has an exact argument allow-list, required-field set and Python type contract. Unknown arguments, missing required arguments and incorrect types are rejected before a handler can be called. Boolean values are not accepted as integers.

## Important execution boundary

The registry describes trusted handlers; it is not itself an approval engine. Read tools are classified as READ. Mutating tools are classified REVERSIBLE and must not be dispatched until milestone 1B.4 implements exact-action approval. Destructive operations remain denied even if approval is later requested.

Existing-file editing is intentionally deferred until checkpoint/rollback support exists in milestone 1B.6. The current `filesystem.edit` operation only creates a new file and refuses to overwrite.

## Not included

No arbitrary command execution, recursive delete, unrestricted file access, external publishing, or automatic task execution. These tools are not yet connected to the CLI or executor. A caller must enforce policy before invoking a registered mutating handler.
