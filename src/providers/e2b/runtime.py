"""E2B code-interpreter sandbox runtime.

E2B provides cloud sandboxes with built-in code execution capabilities.
Unlike the other providers, E2B does **not** use an HTTP-based action
execution server.  Commands are executed directly through the E2B SDK,
and file operations go through a dedicated E2BFileStore wrapper.

Environment variables:
    E2B_API_KEY  - (required) API key for E2B authentication.
    E2B_DOMAIN   - Custom E2B API domain (optional).
"""

from __future__ import annotations

import logging
import os
from typing import Any

from e2b_code_interpreter import Sandbox as E2BSandboxSDK

from src.core.base_runtime import BaseRuntime, RuntimeStatus
from src.core.models import CommandResult, FileContent, RuntimeConfig, SandboxInfo
from src.providers.e2b.filestore import E2BFileStore

logger = logging.getLogger(__name__)


class E2BRuntime(BaseRuntime):
    """Runtime backed by E2B code-interpreter sandboxes.

    E2B sandboxes use direct SDK execution rather than an HTTP action server.
    The runtime supports caching sandbox IDs per session for reattachment.

    Args:
        config: Runtime configuration.
        session_id: Unique session identifier.
        attach_to_existing: Attempt to reconnect to a cached sandbox.
    """

    # Class-level cache for sandbox IDs (shared across instances)
    _sandbox_id_cache: dict[str, str] = {}

    def __init__(
        self,
        config: RuntimeConfig,
        session_id: str = "default",
        attach_to_existing: bool = False,
    ) -> None:
        super().__init__(config, session_id, attach_to_existing)
        self.sandbox: E2BSandboxSDK | None = None
        self.file_store: E2BFileStore | None = None

    # -- Lifecycle ------------------------------------------------------------

    def authenticate(self) -> None:
        """Validate that the E2B API key is available."""
        api_key = os.getenv("E2B_API_KEY")
        if not api_key:
            raise ValueError("E2B_API_KEY environment variable is required")

        # Handle optional custom domain
        domain = os.getenv("E2B_DOMAIN")
        if domain:
            os.environ["E2B_API_URL"] = f"https://{domain}"
            logger.info("Using custom E2B domain: %s", domain)

        logger.info("E2B credentials validated")

    def connect(self) -> SandboxInfo:
        """Create an E2B sandbox or reconnect to a cached one.

        Returns:
            SandboxInfo describing the running sandbox.
        """
        self._set_status(RuntimeStatus.STARTING)

        # Try to attach to an existing sandbox via the ID cache
        if self.attach_to_existing:
            cached_id = self._sandbox_id_cache.get(self.session_id)
            if cached_id:
                try:
                    self.sandbox = E2BSandboxSDK.connect(cached_id)
                    logger.info("Attached to existing E2B sandbox: %s", cached_id)
                except Exception:
                    logger.warning(
                        "Failed to attach to cached sandbox %s, creating new one",
                        cached_id,
                    )
                    self._sandbox_id_cache.pop(self.session_id, None)
                    self.sandbox = None

        # Create a new sandbox if needed
        if self.sandbox is None:
            self.sandbox = E2BSandboxSDK.create()
            sandbox_id = self.sandbox.sandbox_id
            self._sandbox_id_cache[self.session_id] = sandbox_id
            logger.info("Created E2B sandbox: %s", sandbox_id)

        # Set up the file store
        filesystem = getattr(self.sandbox, "files", None) or getattr(
            self.sandbox, "filesystem", None
        )
        if filesystem:
            self.file_store = E2BFileStore(filesystem)

        # Create workspace directory
        workspace = self.config.sandbox.workspace_dir
        self._run_sdk_command(f"mkdir -p {workspace}")

        self._set_status(RuntimeStatus.READY)
        return SandboxInfo(
            sandbox_id=self.sandbox.sandbox_id,
            provider="e2b",
            status="running",
        )

    def execute(self, command: str, timeout: int | None = None) -> CommandResult:
        """Execute a command directly through the E2B SDK.

        Args:
            command: Shell command string.
            timeout: Optional timeout in seconds.

        Returns:
            CommandResult with exit code and combined stdout/stderr.
        """
        if self.sandbox is None:
            raise RuntimeError("E2B runtime is not connected")

        return self._run_sdk_command(command, timeout)

    def run_code(self, code: str) -> dict[str, Any]:
        """Execute Python code via the E2B code interpreter.

        This uses E2B's built-in IPython kernel, which is not available
        with the other providers.

        Args:
            code: Python source code to execute.

        Returns:
            Dict with 'results' (list of output items) and optional 'error'.
        """
        if self.sandbox is None:
            raise RuntimeError("E2B runtime is not connected")

        result = self.sandbox.run_code(code)
        outputs: list[str] = []
        if hasattr(result, "results") and result.results:
            for item in result.results:
                if hasattr(item, "text") and item.text:
                    outputs.append(item.text)
                elif hasattr(item, "html") and item.html:
                    outputs.append(item.html)

        error = getattr(result, "error", None)
        return {"results": outputs, "error": str(error) if error else None}

    def read_file(self, path: str) -> FileContent:
        """Read a file through the E2B filesystem API."""
        if self.file_store is None:
            raise RuntimeError("File store not initialised; call connect() first")
        content = self.file_store.read(path)
        return FileContent(path=path, content=content)

    def write_file(self, path: str, content: str) -> None:
        """Write a file through the E2B filesystem API."""
        if self.file_store is None:
            raise RuntimeError("File store not initialised; call connect() first")
        self.file_store.write(path, content)

    def list_files(self, path: str) -> list[str]:
        """List files through the E2B filesystem API."""
        if self.file_store is None:
            raise RuntimeError("File store not initialised; call connect() first")
        return self.file_store.list(path)

    def close(self) -> None:
        """Close the E2B sandbox and clear the ID cache."""
        if self._closed:
            return
        self._closed = True

        if self.sandbox is not None:
            if not self.attach_to_existing:
                # E2B v2 uses kill(); fall back to close()
                if hasattr(self.sandbox, "kill"):
                    self.sandbox.kill()
                elif hasattr(self.sandbox, "close"):
                    self.sandbox.close()
                self._sandbox_id_cache.pop(self.session_id, None)
                logger.info("E2B sandbox closed and cache cleared")
            else:
                logger.info("E2B connection closed; sandbox kept for reuse")

        self._set_status(RuntimeStatus.CLOSED)

    # -- Private helpers ------------------------------------------------------

    def _run_sdk_command(
        self, command: str, timeout: int | None = None
    ) -> CommandResult:
        """Run a command through the E2B commands API."""
        try:
            result = self.sandbox.commands.run(command)
            output = ""
            if hasattr(result, "stdout") and result.stdout:
                output += result.stdout
            if hasattr(result, "stderr") and result.stderr:
                output += result.stderr
            exit_code = getattr(result, "exit_code", 0) or 0
            return CommandResult(exit_code=exit_code, output=output)
        except Exception as exc:
            logger.error("E2B command failed: %s", exc)
            return CommandResult(exit_code=-1, output=str(exc))
