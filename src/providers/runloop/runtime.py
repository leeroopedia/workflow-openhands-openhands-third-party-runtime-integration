"""Runloop Devbox runtime.

Runloop provides cloud-based development environments ("Devboxes"). This
runtime creates a Devbox with a pre-built OpenHands environment, starts the
action execution server, and exposes it via an HTTP tunnel.

Environment variables:
    RUNLOOP_API_KEY - (required) Bearer token for Runloop API authentication.
"""

from __future__ import annotations

import logging
import os

import httpx
import tenacity
from runloop_api_client import Runloop
from runloop_api_client.types import DevboxView
from runloop_api_client.types.shared_params import LaunchParameters

from src.core.base_runtime import BaseRuntime, RuntimeStatus
from src.core.models import CommandResult, FileContent, RuntimeConfig, SandboxInfo

logger = logging.getLogger(__name__)

CONTAINER_NAME_PREFIX = "openhands-runtime-"


class RunloopRuntime(BaseRuntime):
    """Runtime backed by Runloop Devboxes.

    Runloop Devboxes use a pre-built "openhands" environment with LARGE
    resource allocation.  The action execution server is started via a
    Mamba/Poetry environment wrapper.

    Args:
        config: Runtime configuration.
        session_id: Unique session identifier.
        attach_to_existing: Search for a running Devbox with matching name.
    """

    def __init__(
        self,
        config: RuntimeConfig,
        session_id: str = "default",
        attach_to_existing: bool = False,
    ) -> None:
        super().__init__(config, session_id, attach_to_existing)
        self.runloop_client: Runloop | None = None
        self.devbox: DevboxView | None = None
        self.api_url: str | None = None
        self.container_name = CONTAINER_NAME_PREFIX + session_id

    # -- Lifecycle ------------------------------------------------------------

    def authenticate(self) -> None:
        """Initialise the Runloop SDK client with a bearer token."""
        api_key = os.getenv("RUNLOOP_API_KEY")
        if not api_key:
            raise ValueError("RUNLOOP_API_KEY environment variable is required")

        self.runloop_client = Runloop(bearer_token=api_key)
        logger.info("Runloop client authenticated")

    def connect(self) -> SandboxInfo:
        """Create a Runloop Devbox or attach to an existing one.

        Returns:
            SandboxInfo describing the running Devbox.
        """
        if self.runloop_client is None:
            raise RuntimeError("authenticate() must be called before connect()")

        self._set_status(RuntimeStatus.STARTING)

        if self.attach_to_existing:
            active = self.runloop_client.devboxes.list(status="running").devboxes
            self.devbox = next(
                (d for d in active if d.name == self.session_id), None
            )
            if self.devbox:
                logger.info("Attached to existing Runloop Devbox: %s", self.devbox.id)

        if self.devbox is None:
            self.devbox = self._create_devbox()
            logger.info("Created Runloop Devbox: %s", self.devbox.id)

        # Create an HTTP tunnel to the action server port
        tunnel = self.runloop_client.devboxes.create_tunnel(
            id=self.devbox.id,
            port=self.config.sandbox.action_server_port,
        )
        self.api_url = tunnel.url

        # Wait for the action server to be reachable
        self._wait_until_alive()

        self._set_status(RuntimeStatus.READY)
        return SandboxInfo(
            sandbox_id=self.devbox.id,
            provider="runloop",
            status="running",
            api_url=self.api_url,
        )

    def execute(self, command: str, timeout: int | None = None) -> CommandResult:
        """Execute a command via the action execution server HTTP API."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        timeout = timeout or self.config.sandbox.timeout
        try:
            response = httpx.post(
                f"{self.api_url}/execute",
                json={"command": command, "timeout": timeout},
                timeout=timeout + 10,
            )
            response.raise_for_status()
            data = response.json()
            return CommandResult(
                exit_code=data.get("exit_code", -1),
                output=data.get("output", ""),
            )
        except Exception as exc:
            logger.error("Runloop command execution failed: %s", exc)
            return CommandResult(exit_code=-1, output=str(exc))

    def read_file(self, path: str) -> FileContent:
        """Read a file via the action execution server."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        response = httpx.post(
            f"{self.api_url}/read_file",
            json={"path": path},
            timeout=self.config.sandbox.timeout,
        )
        response.raise_for_status()
        return FileContent(path=path, content=response.json().get("content", ""))

    def write_file(self, path: str, content: str) -> None:
        """Write a file via the action execution server."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        response = httpx.post(
            f"{self.api_url}/write_file",
            json={"path": path, "content": content},
            timeout=self.config.sandbox.timeout,
        )
        response.raise_for_status()

    def list_files(self, path: str) -> list[str]:
        """List files via the action execution server."""
        if self.api_url is None:
            raise RuntimeError("Runtime is not connected")
        response = httpx.post(
            f"{self.api_url}/list_files",
            json={"path": path},
            timeout=self.config.sandbox.timeout,
        )
        response.raise_for_status()
        return response.json().get("files", [])

    def close(self) -> None:
        """Shut down the Runloop Devbox."""
        if self._closed:
            return
        self._closed = True

        if self.attach_to_existing:
            logger.info("Keeping Devbox alive (attach_to_existing=True)")
            return

        if self.devbox is not None and self.runloop_client is not None:
            self.runloop_client.devboxes.shutdown(self.devbox.id)
            logger.info("Runloop Devbox shut down: %s", self.devbox.id)

        self._set_status(RuntimeStatus.CLOSED)

    # -- Private helpers ------------------------------------------------------

    def _create_devbox(self) -> DevboxView:
        """Create a new Runloop Devbox and wait for it to start running."""
        port = self.config.sandbox.action_server_port

        start_cmd = (
            "export MAMBA_ROOT_PREFIX=/openhands/micromamba && "
            "cd /openhands/code && "
            "/openhands/micromamba/bin/micromamba run -n openhands "
            "poetry config virtualenvs.path /openhands/poetry && "
            f"python -m openhands.runtime.action_execution_server --port {port}"
        )
        entrypoint = f"sudo bash -c '{start_cmd}'"

        env_vars = {}
        if self.config.debug:
            env_vars["DEBUG"] = "true"

        devbox = self.runloop_client.devboxes.create(
            entrypoint=entrypoint,
            name=self.session_id,
            environment_variables=env_vars,
            prebuilt="openhands",
            launch_parameters=LaunchParameters(
                available_ports=[port, self.config.sandbox.vscode_port],
                resource_size_request="LARGE",
                launch_commands=[
                    f"mkdir -p {self.config.sandbox.workspace_dir}"
                ],
            ),
            metadata={"container-name": self.container_name},
        )
        return self._wait_for_devbox(devbox)

    @tenacity.retry(
        stop=tenacity.stop_after_attempt(120),
        wait=tenacity.wait_fixed(1),
    )
    def _wait_for_devbox(self, devbox: DevboxView) -> DevboxView:
        """Poll the Devbox status until it reaches 'running'."""
        devbox = self.runloop_client.devboxes.retrieve(id=devbox.id)
        if devbox.status != "running":
            raise ConnectionRefusedError(
                f"Devbox {devbox.id} not yet running (status={devbox.status})"
            )
        logger.debug("Devbox %s is running", devbox.id)
        return devbox

    @tenacity.retry(
        stop=tenacity.stop_after_delay(120),
        wait=tenacity.wait_fixed(1),
        reraise=True,
    )
    def _wait_until_alive(self) -> None:
        """Poll the action server /alive endpoint until it responds."""
        resp = httpx.get(f"{self.api_url}/alive", timeout=5)
        resp.raise_for_status()
        logger.info("Runloop action server is alive")
