"""Runtime factory — create a provider instance by name.

The factory maps the ``provider`` field from the configuration to the
concrete runtime class.
"""

from __future__ import annotations

from src.core.base_runtime import BaseRuntime
from src.core.models import RuntimeConfig
from src.providers.daytona.runtime import DaytonaRuntime
from src.providers.e2b.runtime import E2BRuntime
from src.providers.modal.runtime import ModalRuntime
from src.providers.runloop.runtime import RunloopRuntime

_PROVIDERS: dict[str, type[BaseRuntime]] = {
    "daytona": DaytonaRuntime,
    "e2b": E2BRuntime,
    "modal": ModalRuntime,
    "runloop": RunloopRuntime,
}


def create_runtime(
    config: RuntimeConfig,
    session_id: str = "default",
    attach_to_existing: bool = False,
) -> BaseRuntime:
    """Instantiate the runtime corresponding to ``config.provider``.

    Args:
        config: Runtime configuration (must include a valid provider name).
        session_id: Unique session identifier.
        attach_to_existing: Reuse an existing sandbox if available.

    Returns:
        An uninitialised BaseRuntime subclass instance.

    Raises:
        ValueError: If the provider name is unknown.
    """
    provider = config.provider.lower()
    cls = _PROVIDERS.get(provider)
    if cls is None:
        supported = ", ".join(sorted(_PROVIDERS))
        raise ValueError(
            f"Unknown provider '{provider}'. Supported providers: {supported}"
        )
    return cls(config=config, session_id=session_id, attach_to_existing=attach_to_existing)
