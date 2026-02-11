"""Data models for runtime integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


@dataclass
class SandboxConfig:
    """Configuration for sandbox creation."""

    container_image: str = "ghcr.io/all-hands-ai/runtime:latest"
    workspace_dir: str = "/workspace"
    timeout: int = 120
    action_server_port: int = 4444
    vscode_port: int = 4445


@dataclass
class RuntimeConfig:
    """Top-level runtime configuration."""

    provider: str = "daytona"
    sandbox: SandboxConfig = field(default_factory=SandboxConfig)
    debug: bool = False


@dataclass
class CommandResult:
    """Result of executing a command in a sandbox."""

    exit_code: int
    output: str

    @property
    def success(self) -> bool:
        return self.exit_code == 0


@dataclass
class FileContent:
    """Content of a file read from a sandbox."""

    path: str
    content: str


@dataclass
class SandboxInfo:
    """Information about a running sandbox."""

    sandbox_id: str
    provider: str
    status: str
    api_url: str | None = None
    vscode_url: str | None = None
