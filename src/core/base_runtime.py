"""Base runtime class defining the interface all providers must implement.

All four cloud sandbox providers (Daytona, E2B, Modal, Runloop) follow a
common lifecycle:

    1. authenticate   - Validate provider credentials
    2. connect        - Create or attach to a sandbox
    3. execute        - Run commands inside the sandbox
    4. read_file / write_file / list_files - Filesystem operations
    5. close          - Tear down the sandbox

This module defines the abstract base that each provider implements.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from src.core.models import CommandResult, FileContent, RuntimeConfig, SandboxInfo

logger = logging.getLogger(__name__)


class RuntimeStatus(Enum):
    """Lifecycle status of a runtime instance."""

    INITIALIZING = "initializing"
    STARTING = "starting"
    READY = "ready"
    FAILED = "failed"
    CLOSED = "closed"


class BaseRuntime(ABC):
    """Abstract base class for third-party runtime providers.

    Each provider subclass must implement the abstract methods to handle
    sandbox creation, command execution, file operations, and cleanup.

    Args:
        config: Runtime configuration.
        session_id: Unique session identifier.
        attach_to_existing: If True, try to reuse an existing sandbox.
    """

    def __init__(
        self,
        config: RuntimeConfig,
        session_id: str = "default",
        attach_to_existing: bool = False,
    ) -> None:
        self.config = config
        self.session_id = session_id
        self.attach_to_existing = attach_to_existing
        self.status = RuntimeStatus.INITIALIZING
        self._closed = False

    # -- Lifecycle ------------------------------------------------------------

    @abstractmethod
    def authenticate(self) -> None:
        """Validate provider credentials and initialize the SDK client.

        Raises:
            ValueError: If required credentials are missing.
            ConnectionError: If authentication fails.
        """

    @abstractmethod
    def connect(self) -> SandboxInfo:
        """Create a new sandbox or attach to an existing one.

        Returns:
            SandboxInfo with the sandbox ID and connection details.

        Raises:
            RuntimeError: If sandbox creation or attachment fails.
        """

    @abstractmethod
    def execute(self, command: str, timeout: int | None = None) -> CommandResult:
        """Execute a shell command inside the sandbox.

        Args:
            command: Shell command string.
            timeout: Optional timeout in seconds (defaults to config value).

        Returns:
            CommandResult with exit code and output.
        """

    @abstractmethod
    def read_file(self, path: str) -> FileContent:
        """Read a file from the sandbox filesystem.

        Args:
            path: Absolute path inside the sandbox.

        Returns:
            FileContent with the file path and content string.
        """

    @abstractmethod
    def write_file(self, path: str, content: str) -> None:
        """Write content to a file in the sandbox filesystem.

        Args:
            path: Absolute path inside the sandbox.
            content: File content to write.
        """

    @abstractmethod
    def list_files(self, path: str) -> list[str]:
        """List files in a directory inside the sandbox.

        Args:
            path: Absolute path to a directory.

        Returns:
            List of file/directory names.
        """

    @abstractmethod
    def close(self) -> None:
        """Shut down and clean up the sandbox.

        Implementations should be idempotent (safe to call multiple times).
        """

    # -- Helpers --------------------------------------------------------------

    def _set_status(self, status: RuntimeStatus) -> None:
        self.status = status
        logger.info("Runtime %s status: %s", self.session_id, status.value)

    def get_info(self) -> dict[str, Any]:
        """Return a summary dict of the current runtime state."""
        return {
            "session_id": self.session_id,
            "provider": self.config.provider,
            "status": self.status.value,
            "attach_to_existing": self.attach_to_existing,
        }
