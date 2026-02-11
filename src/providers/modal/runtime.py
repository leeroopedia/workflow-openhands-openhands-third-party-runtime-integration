"""Modal serverless sandbox runtime.

Modal provides serverless cloud compute.  This runtime creates sandboxes
using Modal's ``Sandbox.create()`` API and communicates with the action
execution server over an encrypted HTTP tunnel.

Environment variables:
    MODAL_TOKEN_ID     - (required) Modal API token ID.
    MODAL_TOKEN_SECRET - (required) Modal API token secret.
"""

from __future__ import annotations

import logging
import os
import time

import httpx
import modal
import tenacity

from src.core.base_runtime import BaseRuntime, RuntimeStatus
from src.core.models import CommandResult, FileContent, RuntimeConfig, SandboxInfo

logger = logging.getLogger(__name__)

# In-process mapping of session_id -> Modal sandbox object_id for reattachment
_MODAL_RUNTIME_IDS: dict[str, str] = {}


class ModalRuntime(BaseRuntime):
    """Runtime backed by Modal serverless sandboxes.

    Modal sandboxes are created from Docker images and expose encrypted
    tunnels for the action execution server (port 3000) and VSCode (port 4445).
    A 20-second stabilisation wait is applied after creation to avoid
    ``RemoteProtocolError``.

    Args:
        config: Runtime configuration.
        session_id: Unique session identifier.
        attach_to_existing: Attempt to reuse a sandbox by object ID.
    """

    def __init__(
        self,
        config: RuntimeConfig,
        session_id: str = "default",
        attach_to_existing: bool = False,
    ) -> None:
        super().__init__(config, session_id, attach_to_existing)
        self.modal_client: modal.Client | None = None
        self.app: modal.App | None = None
        self.sandbox: modal.Sandbox | None = None
        self.api_url: str | None = None
        # Modal uses an arbitrary container-private port
        self.container_port = 3000
        self._vscode_port = config.sandbox.vscode_port

    # -- Lifecycle ------------------------------------------------------------

    def authenticate(self) -> None:
        """Initialise the Modal client using token credentials."""
        token_id = os.getenv("MODAL_TOKEN_ID")
        token_secret = os.getenv("MODAL_TOKEN_SECRET")

        if not token_id:
            raise ValueError("MODAL_TOKEN_ID environment variable is required")
        if not token_secret:
            raise ValueError("MODAL_TOKEN_SECRET environment variable is required")

        self.modal_client = modal.Client.from_credentials(token_id, token_secret)
        self.app = modal.App.lookup(
            "openhands", create_if_missing=True, client=self.modal_client
        )
        logger.info("Modal client authenticated")

    def connect(self) -> SandboxInfo:
        """Create a Modal sandbox or attach to an existing one.

        Returns:
            SandboxInfo describing the running sandbox.
        """
        if self.modal_client is None or self.app is None:
            raise RuntimeError("authenticate() must be called before connect()")

        self._set_status(RuntimeStatus.STARTING)

        image = self._build_image()

        if self.attach_to_existing and self.session_id in _MODAL_RUNTIME_IDS:
            sandbox_id = _MODAL_RUNTIME_IDS[self.session_id]
            logger.info("Attaching to existing Modal sandbox: %s", sandbox_id)
            self.sandbox = modal.Sandbox.from_id(
                sandbox_id, client=self.modal_client
            )
        else:
            self._create_sandbox(image)

        if self.sandbox is None:
            raise RuntimeError("Failed to initialise Modal sandbox")

        # Get the tunnel URL for the action server
        tunnel = self.sandbox.tunnels()[self.container_port]
        self.api_url = tunnel.url

        # Wait for the sandbox to stabilise
        logger.info("Waiting 20s for container stabilisation...")
        time.sleep(20)

        # Wait for the action server to respond
        self._wait_until_alive()

        self._set_status(RuntimeStatus.READY)
        return SandboxInfo(
            sandbox_id=_MODAL_RUNTIME_IDS.get(self.session_id, "unknown"),
            provider="modal",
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
            logger.error("Modal command execution failed: %s", exc)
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
        """Terminate the Modal sandbox."""
        if self._closed:
            return
        self._closed = True

        if not self.attach_to_existing and self.sandbox is not None:
            self.sandbox.terminate()
            logger.info("Modal sandbox terminated")

        self._set_status(RuntimeStatus.CLOSED)

    # -- Private helpers ------------------------------------------------------

    def _build_image(self) -> modal.Image:
        """Build a Modal image from the configured container image."""
        image = modal.Image.from_registry(self.config.sandbox.container_image)
        # Disable bracketed paste to avoid pexpect issues
        image = image.run_commands(
            'echo "set enable-bracketed-paste off" >> /etc/inputrc && '
            "echo 'export INPUTRC=/etc/inputrc' >> /etc/bash.bashrc"
        )
        return image

    def _create_sandbox(self, image: modal.Image) -> None:
        """Create a new Modal sandbox with encrypted port tunnels."""
        env_vars: dict[str, str | None] = {
            "port": str(self.container_port),
            "PYTHONUNBUFFERED": "1",
            "VSCODE_PORT": str(self._vscode_port),
        }
        if self.config.debug:
            env_vars["DEBUG"] = "true"

        env_secret = modal.Secret.from_dict(env_vars)

        start_cmd = [
            "python",
            "-m",
            "openhands.runtime.action_execution_server",
            "--port",
            str(self.container_port),
        ]

        self.sandbox = modal.Sandbox.create(
            *start_cmd,
            secrets=[env_secret],
            workdir="/openhands/code",
            encrypted_ports=[self.container_port, self._vscode_port],
            image=image,
            app=self.app,
            client=self.modal_client,
            timeout=60 * 60,
        )
        _MODAL_RUNTIME_IDS[self.session_id] = self.sandbox.object_id
        logger.info("Created Modal sandbox: %s", self.sandbox.object_id)

    @tenacity.retry(
        stop=tenacity.stop_after_delay(120),
        retry=tenacity.retry_if_exception_type(
            (ConnectionError, httpx.NetworkError)
        ),
        wait=tenacity.wait_fixed(2),
        reraise=True,
    )
    def _wait_until_alive(self) -> None:
        """Poll the action server until it responds."""
        resp = httpx.get(f"{self.api_url}/alive", timeout=5)
        resp.raise_for_status()
        logger.info("Modal action server is alive")
