"""Tests for the runtime factory and configuration loading."""

from __future__ import annotations

import os
import tempfile

import pytest

from src.core.models import RuntimeConfig, SandboxConfig
from src.providers.daytona.runtime import DaytonaRuntime
from src.providers.e2b.runtime import E2BRuntime
from src.providers.modal.runtime import ModalRuntime
from src.providers.runloop.runtime import RunloopRuntime
from src.utils.config_loader import load_config
from src.utils.factory import create_runtime


class TestFactory:
    """Tests for create_runtime()."""

    def _make_config(self, provider: str) -> RuntimeConfig:
        return RuntimeConfig(provider=provider, sandbox=SandboxConfig())

    def test_create_daytona(self):
        rt = create_runtime(self._make_config("daytona"))
        assert isinstance(rt, DaytonaRuntime)

    def test_create_e2b(self):
        rt = create_runtime(self._make_config("e2b"))
        assert isinstance(rt, E2BRuntime)

    def test_create_modal(self):
        rt = create_runtime(self._make_config("modal"))
        assert isinstance(rt, ModalRuntime)

    def test_create_runloop(self):
        rt = create_runtime(self._make_config("runloop"))
        assert isinstance(rt, RunloopRuntime)

    def test_unknown_provider_raises(self):
        with pytest.raises(ValueError, match="Unknown provider"):
            create_runtime(self._make_config("nonexistent"))

    def test_case_insensitive(self):
        rt = create_runtime(self._make_config("Daytona"))
        assert isinstance(rt, DaytonaRuntime)

    def test_session_id_passed(self):
        rt = create_runtime(self._make_config("e2b"), session_id="my-session")
        assert rt.session_id == "my-session"

    def test_attach_flag_passed(self):
        rt = create_runtime(self._make_config("modal"), attach_to_existing=True)
        assert rt.attach_to_existing is True


class TestConfigLoader:
    """Tests for load_config()."""

    def test_load_valid_config(self):
        content = """\
provider: e2b
sandbox:
  container_image: my-image:latest
  timeout: 60
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(content)
            f.flush()
            cfg = load_config(f.name)

        assert cfg.provider == "e2b"
        assert cfg.sandbox.container_image == "my-image:latest"
        assert cfg.sandbox.timeout == 60
        os.unlink(f.name)

    def test_missing_file_raises(self):
        with pytest.raises(FileNotFoundError):
            load_config("/nonexistent/path.yaml")

    def test_defaults_applied(self):
        content = "provider: runloop\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(content)
            f.flush()
            cfg = load_config(f.name)

        assert cfg.sandbox.action_server_port == 4444
        assert cfg.sandbox.workspace_dir == "/workspace"
        os.unlink(f.name)
