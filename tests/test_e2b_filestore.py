"""Tests for the E2B file store adapter."""

from __future__ import annotations

from src.providers.e2b.filestore import E2BFileStore


class FakeFilesystem:
    """In-memory filesystem stub for testing."""

    def __init__(self):
        self._files: dict[str, str] = {}

    def write(self, path: str, contents: str | bytes) -> None:
        self._files[path] = contents if isinstance(contents, str) else contents.decode()

    def read(self, path: str) -> str:
        return self._files[path]

    def list(self, path: str) -> list[str]:
        return [p for p in self._files if p.startswith(path)]

    def delete(self, path: str) -> None:
        self._files.pop(path, None)


class TestE2BFileStore:
    def setup_method(self):
        self.fs = FakeFilesystem()
        self.store = E2BFileStore(self.fs)

    def test_write_and_read(self):
        self.store.write("/tmp/test.txt", "hello world")
        assert self.store.read("/tmp/test.txt") == "hello world"

    def test_list(self):
        self.store.write("/workspace/a.py", "a")
        self.store.write("/workspace/b.py", "b")
        files = self.store.list("/workspace")
        assert len(files) == 2

    def test_delete(self):
        self.store.write("/tmp/del.txt", "gone")
        self.store.delete("/tmp/del.txt")
        assert "/tmp/del.txt" not in self.fs._files
