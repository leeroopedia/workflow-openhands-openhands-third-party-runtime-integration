"""E2B filesystem adapter.

Wraps the E2B sandbox filesystem API behind a simple read/write/list/delete
interface so it can be used uniformly in the runtime.
"""

from __future__ import annotations

from typing import Protocol


class SupportsFilesystemOperations(Protocol):
    """Minimal filesystem interface expected from the E2B SDK."""

    def write(self, path: str, contents: str | bytes) -> None: ...
    def read(self, path: str) -> str: ...
    def list(self, path: str) -> list[str]: ...
    def delete(self, path: str) -> None: ...


class E2BFileStore:
    """Thin wrapper around an E2B sandbox filesystem object.

    Args:
        filesystem: An object implementing SupportsFilesystemOperations
                    (typically ``sandbox.files`` or ``sandbox.filesystem``).
    """

    def __init__(self, filesystem: SupportsFilesystemOperations) -> None:
        self.filesystem = filesystem

    def write(self, path: str, contents: str | bytes) -> None:
        """Write *contents* to *path* inside the sandbox."""
        self.filesystem.write(path, contents)

    def read(self, path: str) -> str:
        """Read and return the text content at *path*."""
        return self.filesystem.read(path)

    def list(self, path: str) -> list[str]:
        """List entries in directory *path*."""
        return self.filesystem.list(path)

    def delete(self, path: str) -> None:
        """Delete the file or directory at *path*."""
        self.filesystem.delete(path)
