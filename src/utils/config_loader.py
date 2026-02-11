"""Load runtime configuration from YAML files.

Reads a YAML config file and returns a RuntimeConfig dataclass populated
with the values.  Missing keys fall back to the dataclass defaults.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from src.core.models import RuntimeConfig, SandboxConfig

logger = logging.getLogger(__name__)


def load_config(path: str | Path) -> RuntimeConfig:
    """Parse a YAML config file into a RuntimeConfig.

    Args:
        path: Path to a YAML configuration file.

    Returns:
        Populated RuntimeConfig instance.

    Raises:
        FileNotFoundError: If *path* does not exist.
        yaml.YAMLError: If the file contains invalid YAML.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path) as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    sandbox_raw = raw.get("sandbox", {})
    sandbox_cfg = SandboxConfig(
        container_image=sandbox_raw.get("container_image", SandboxConfig.container_image),
        workspace_dir=sandbox_raw.get("workspace_dir", SandboxConfig.workspace_dir),
        timeout=sandbox_raw.get("timeout", SandboxConfig.timeout),
        action_server_port=sandbox_raw.get("action_server_port", SandboxConfig.action_server_port),
        vscode_port=sandbox_raw.get("vscode_port", SandboxConfig.vscode_port),
    )

    log_cfg = raw.get("logging", {})
    log_level = log_cfg.get("level", "INFO")
    log_format = log_cfg.get(
        "format", "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )
    logging.basicConfig(level=getattr(logging, log_level, logging.INFO), format=log_format)

    config = RuntimeConfig(
        provider=raw.get("provider", "daytona"),
        sandbox=sandbox_cfg,
        debug=raw.get("debug", False),
    )
    logger.info("Loaded configuration for provider=%s", config.provider)
    return config
