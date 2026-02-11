"""Tests for core data models."""

from __future__ import annotations

from src.core.models import CommandResult, FileContent, SandboxConfig, SandboxInfo


class TestCommandResult:
    def test_success_true(self):
        r = CommandResult(exit_code=0, output="ok")
        assert r.success is True

    def test_success_false(self):
        r = CommandResult(exit_code=1, output="fail")
        assert r.success is False


class TestSandboxConfig:
    def test_defaults(self):
        cfg = SandboxConfig()
        assert cfg.action_server_port == 4444
        assert cfg.vscode_port == 4445
        assert cfg.timeout == 120
        assert cfg.workspace_dir == "/workspace"


class TestSandboxInfo:
    def test_fields(self):
        info = SandboxInfo(
            sandbox_id="abc",
            provider="e2b",
            status="running",
            api_url="http://localhost",
        )
        assert info.sandbox_id == "abc"
        assert info.provider == "e2b"


class TestFileContent:
    def test_fields(self):
        fc = FileContent(path="/tmp/x.txt", content="hello")
        assert fc.path == "/tmp/x.txt"
        assert fc.content == "hello"
