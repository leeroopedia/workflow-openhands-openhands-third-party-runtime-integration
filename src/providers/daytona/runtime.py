"""Daytona cloud sandbox runtime.

Daytona provides cloud-based development sandboxes. This runtime creates
sandboxes from container image snapshots and communicates with the action
execution server over HTTP.

Environment variables:
    DAYTONA_API_KEY   - (required) API key for authentication.
    DAYTONA_API_URL   - API endpoint (default: https://app.daytona.io/api).
    DAYTONA_TARGET    - Deployment target region (default: eu).
    DAYTONA_DISABLE_AUTO_STOP - Set "true" to disable auto-stop.
    DAYTONA_DELETE_ON_CLOSE   - Set "true" to delete sandbox on close.
"""

from __future__ import annotations

import logging
import os

import httpx
import tenacity
from daytona import (
    CreateSandboxFromSnapshotParams,
    Daytona,
    DaytonaConfig,
    Sandbox,
    SessionExecuteRequest,
)

from src.core.base_runtime import BaseRuntime, RuntimeStatus
from src.core.models import CommandResult, FileContent, RuntimeConfig, SandboxInfo

logger = logging.getLogger(__name__)

OPENHANDS_SID_LABEL = "OpenHands_SID"


class DaytonaRuntime(BaseRuntime):
    """Runtime backed by Daytona cloud sandboxes.

    Daytona sandboxes are created from container image snapshots and expose
    an HTTP-based action execution server on port 4444.  The runtime supports
    attaching to existing sandboxes via session-ID labels and configurable
    auto-stop / delete-on-close behaviour.

    Args:
        config: Runtime configuration.
        session_id: Unique session identifier used as a sandbox label.
        attach_to_existing: Attempt to reuse a sandbox with a matching label.
    """

    def __init__(
        self,
        config: RuntimeConfig,
        session_id: str = "default",
        attach_to_existing: bool = False,
    ) -> None:
        super().__init__(config, session_id, attach_to_existing)
        self.sandbox: Sandbox | None = None
        self.daytona_client: Daytona | None = None
        self.api_url: str | None = None
        self._vscode_url: str | None = None

    # -- Lifecycle ------------------------------------------------------------

    def authenticate(self) -> None:
        """Initialize the Daytona SDK client with API key credentials."""
        api_key = os.getenv("DAYTONA_API_KEY")
        if not api_key:
            raise ValueError(
                "DAYTONA_API_KEY environment variable is required"
            )

        api_url = os.getenv("DAYTONA_API_URL", "https://app.daytona.io/api")
        target = os.getenv("DAYTONA_TARGET", "eu")

        daytona_config = DaytonaConfig(
            api_key=api_key,
            server_url=api_url,
            target=target,
        )
        self.daytona_client = Daytona(daytona_config)
        logger.info("Daytona client authenticated (url=%s, target=%s)", api_url, target)

    def connect(self) -> SandboxInfo:
        """Create a Daytona sandbox or attach to an existing one.

        When *attach_to_existing* is True, the runtime searches for a sandbox
        labelled with the current session ID.  If none is found (or the flag is
        False), a new sandbox is created from the configured container image.

        Returns:
            SandboxInfo describing the running sandbox.
        """
        if self.daytona_client is None:
            raise RuntimeError("authenticate() must be called before connect()")

        self._set_status(RuntimeStatus.STARTING)

        if self.attach_to_existing:
            self.sandbox = self._get_existing_sandbox()

        if self.sandbox is None:
            self.sandbox = self._create_sandbox()
            logger.info("Created new Daytona sandbox for session %s", self.session_id)

        # Handle stopped sandboxes
        if self.sandbox.state == "stopping":
            logger.info("Waiting for Daytona sandbox to finish stopping...")
            self.sandbox.wait_for_sandbox_stop()

        if self.sandbox.state == "stopped":
            logger.info("Starting stopped Daytona sandbox...")
            self.sandbox.start()

        # Start the action execution server
        self._start_action_server()

        # Construct the API url from the sandbox preview link
        self.api_url = self.sandbox.get_preview_link(
            self.config.sandbox.action_server_port
        ).url

        # Wait for the action server to respond
        self._wait_until_alive()

        self._set_status(RuntimeStatus.READY)
        return SandboxInfo(
            sandbox_id=self.session_id,
            provider="daytona",
            status="running",
            api_url=self.api_url,
        )

    def execute(self, command: str, timeout: int | None = None) -> CommandResult:
        """Execute a command via the action execution server HTTP API.

        Retries on HTTP 502 errors with exponential back-off.
        """
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")

        timeout = timeout or self.config.sandbox.timeout
        try:
            response = self._send_request(
                "POST",
                f"{self.api_url}/execute",
                json={"command": command, "timeout": timeout},
                timeout=timeout + 10,
            )
            data = response.json()
            return CommandResult(
                exit_code=data.get("exit_code", -1),
                output=data.get("output", ""),
            )
        except Exception as exc:
            logger.error("Command execution failed: %s", exc)
            return CommandResult(exit_code=-1, output=str(exc))

    def read_file(self, path: str) -> FileContent:
        """Read a file via the action execution server."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        response = self._send_request(
            "POST", f"{self.api_url}/read_file", json={"path": path}
        )
        data = response.json()
        return FileContent(path=path, content=data.get("content", ""))

    def write_file(self, path: str, content: str) -> None:
        """Write a file via the action execution server."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        self._send_request(
            "POST",
            f"{self.api_url}/write_file",
            json={"path": path, "content": content},
        )

    def list_files(self, path: str) -> list[str]:
        """List files via the action execution server."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        response = self._send_request(
            "POST", f"{self.api_url}/list_files", json={"path": path}
        )
        return response.json().get("files", [])

    def close(self) -> None:
        """Stop or delete the Daytona sandbox."""
        if self._closed:
            return
        self._closed = True

        if self.attach_to_existing:
            logger.info("Keeping sandbox alive (attach_to_existing=True)")
            return

        if self.sandbox is not None:
            delete_on_close = (
                os.getenv("DAYTONA_DELETE_ON_CLOSE", "false").lower() == "true"
            )
            if delete_on_close:
                self.sandbox.delete()
                logger.info("Daytona sandbox deleted")
            else:
                if self.sandbox.state == "started":
                    self.sandbox.stop()
                    logger.info("Daytona sandbox stopped")

        self._set_status(RuntimeStatus.CLOSED)

    # -- Private helpers ------------------------------------------------------

    def _get_existing_sandbox(self) -> Sandbox | None:
        """Find an existing sandbox with a matching session-ID label."""
        try:
            sandboxes = self.daytona_client.list({OPENHANDS_SID_LABEL: self.session_id})
            if len(sandboxes) == 1:
                logger.info("Attached to existing Daytona sandbox: %s", self.session_id)
                return sandboxes[0]
            if len(sandboxes) > 1:
                logger.warning("Multiple sandboxes found for session %s", self.session_id)
        except Exception:
            logger.warning("Failed to list existing sandboxes", exc_info=True)
        return None

    def _create_sandbox(self) -> Sandbox:
        """Create a new Daytona sandbox from a container image snapshot."""
        disable_auto_stop = (
            os.getenv("DAYTONA_DISABLE_AUTO_STOP", "false").lower() == "true"
        )
        auto_stop_interval = 0 if disable_auto_stop else 60

        env_vars = {
            "port": str(self.config.sandbox.action_server_port),
            "PYTHONUNBUFFERED": "1",
            "VSCODE_PORT": str(self.config.sandbox.vscode_port),
        }
        if self.config.debug:
            env_vars["DEBUG"] = "true"

        params = CreateSandboxFromSnapshotParams(
            language="python",
            snapshot=self.config.sandbox.container_image,
            public=True,
            env_vars=env_vars,
            labels={OPENHANDS_SID_LABEL: self.session_id},
            auto_stop_interval=auto_stop_interval,
        )
        return self.daytona_client.create(params)

    def _start_action_server(self) -> None:
        """Launch the action execution server inside the sandbox."""
        if self.sandbox is None:
            raise RuntimeError("Sandbox is not initialised")

        start_cmd = (
            f"mkdir -p {self.config.sandbox.workspace_dir} && "
            f"cd /openhands/code && "
            f"python -m openhands.runtime.action_execution_server "
            f"--port {self.config.sandbox.action_server_port}"
        )
        logger.debug("Starting action server: %s", start_cmd)

        session_name = "action-execution-server"
        self.sandbox.process.create_session(session_name)
        self.sandbox.process.execute_session_command(
            session_name,
            SessionExecuteRequest(command=start_cmd, var_async=True),
        )

    @tenacity.retry(
        stop=tenacity.stop_after_delay(120),
        wait=tenacity.wait_fixed(1),
        reraise=True,
    )
    def _wait_until_alive(self) -> None:
        """Poll the action server /alive endpoint until it responds."""
        resp = httpx.get(f"{self.api_url}/alive", timeout=5)
        resp.raise_for_status()
        logger.info("Daytona action server is alive")

    @tenacity.retry(
        retry=tenacity.retry_if_exception(
            lambda exc: (
                isinstance(exc, httpx.HTTPStatusError)
                and exc.response.status_code == 502
            )
        ),
        stop=tenacity.stop_after_delay(120),
        wait=tenacity.wait_fixed(1),
        reraise=True,
    )
    def _send_request(self, method: str, url: str, **kwargs) -> httpx.Response:
        """Send an HTTP request to the action server with 502 retry."""
        timeout = kwargs.pop("timeout", self.config.sandbox.timeout)
        response = httpx.request(method, url, timeout=timeout, **kwargs)
        response.raise_for_status()
        return response
