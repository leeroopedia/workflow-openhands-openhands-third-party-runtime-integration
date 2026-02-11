# Third-Party Runtime Integration

> Provision and manage AI agent execution in cloud sandbox environments (Daytona, E2B, Modal, Runloop) through a unified interface.

## Overview

### What is this?

This project provides a unified way to run code in isolated cloud sandboxes from four different providers. Instead of learning each provider's SDK separately, you work with a single interface that handles authentication, sandbox creation, command execution, file operations, and cleanup across all four backends.

### Why use this?

When running AI agents (like OpenHands) that need to execute arbitrary code, you need a secure, isolated sandbox environment. Docker works locally, but in cloud deployments or environments without Docker access, you need a third-party sandbox provider. This workflow eliminates the complexity of integrating with multiple providers by offering a consistent lifecycle:

1. **Authenticate** with the provider API
2. **Create** (or reattach to) a cloud sandbox
3. **Execute** commands and manage files
4. **Clean up** when done

Without this, you'd need to write and maintain separate integration code for each provider.

### When to use this?

- You're deploying OpenHands (or a similar agent framework) in a cloud environment
- You don't have access to Docker on the host machine
- You need provider-specific features like GPU access (Modal), prebuilt environments (Runloop), persistent snapshots (Daytona), or built-in code interpretation (E2B)
- You want to switch between providers without rewriting your integration code

**Example use cases:**

- Running an AI coding agent in an E2B sandbox with built-in IPython support
- Deploying OpenHands on a server without Docker, using Daytona for sandboxing
- Leveraging Modal's serverless infrastructure for on-demand agent execution
- Using Runloop's prebuilt environments with large resource allocations

---

## Quick Start

### Prerequisites

- Python 3.10+
- An API key for at least one supported provider:
  - **Daytona**: `DAYTONA_API_KEY`
  - **E2B**: `E2B_API_KEY`
  - **Modal**: `MODAL_TOKEN_ID` + `MODAL_TOKEN_SECRET`
  - **Runloop**: `RUNLOOP_API_KEY`

### Installation

```bash
git clone https://github.com/leeroopedia/workflow-openhands-openhands-third-party-runtime-integration.git
cd workflow-openhands-openhands-third-party-runtime-integration
pip install -r requirements.txt
```

### Basic Usage

```bash
# Check which providers are configured
python scripts/check_provider.py --all

# Run a sandbox with the default provider (Daytona)
export DAYTONA_API_KEY="your-key-here"
python scripts/run_sandbox.py --config config/default.yaml --command "echo hello world"

# Use a specific provider
export E2B_API_KEY="your-key-here"
python scripts/run_sandbox.py --config config/default.yaml --provider e2b --command "python --version"

# Interactive mode
python scripts/run_sandbox.py --provider e2b --interactive
```

---

## Project Structure

```
workflow-openhands-openhands-third-party-runtime-integration/
├── README.md
├── requirements.txt
├── .gitignore
├── config/
│   └── default.yaml                  # Default configuration
├── src/
│   ├── __init__.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── base_runtime.py           # Abstract base class for all providers
│   │   └── models.py                 # Shared data models
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── daytona/
│   │   │   ├── __init__.py
│   │   │   └── runtime.py            # Daytona sandbox runtime
│   │   ├── e2b/
│   │   │   ├── __init__.py
│   │   │   ├── runtime.py            # E2B code-interpreter runtime
│   │   │   └── filestore.py          # E2B filesystem adapter
│   │   ├── modal/
│   │   │   ├── __init__.py
│   │   │   └── runtime.py            # Modal serverless runtime
│   │   └── runloop/
│   │       ├── __init__.py
│   │       └── runtime.py            # Runloop Devbox runtime
│   └── utils/
│       ├── __init__.py
│       ├── config_loader.py          # YAML config parser
│       └── factory.py                # Provider factory
├── scripts/
│   ├── run_sandbox.py                # Main entry point
│   └── check_provider.py            # Credential verification
└── tests/
    ├── __init__.py
    ├── test_factory.py               # Factory and config tests
    ├── test_models.py                # Data model tests
    └── test_e2b_filestore.py         # E2B filestore unit tests
```

**Why this structure?**

The codebase is organised around the **provider pattern**: each cloud sandbox provider gets its own directory under `src/providers/`, keeping provider-specific logic isolated. Shared abstractions (`BaseRuntime`, data models) live in `src/core/`, and cross-cutting concerns (config loading, the factory) live in `src/utils/`. This mirrors how the original OpenHands project structures its third-party runtimes and makes it straightforward to add new providers.

---

## Configuration

All settings are defined in `config/default.yaml`. You can create additional YAML files for different environments and pass them via `--config`.

### Key Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| `provider` | Cloud provider to use | `daytona` |
| `sandbox.container_image` | Container image for the sandbox | `ghcr.io/all-hands-ai/runtime:latest` |
| `sandbox.workspace_dir` | Working directory inside sandbox | `/workspace` |
| `sandbox.timeout` | Command timeout (seconds) | `120` |
| `sandbox.action_server_port` | HTTP port for action server | `4444` |
| `sandbox.vscode_port` | Port for VSCode server | `4445` |

### Environment Variables

| Variable | Provider | Required | Description |
|----------|----------|----------|-------------|
| `DAYTONA_API_KEY` | Daytona | Yes | API key for Daytona |
| `DAYTONA_API_URL` | Daytona | No | API endpoint (default: `https://app.daytona.io/api`) |
| `DAYTONA_TARGET` | Daytona | No | Deployment region (default: `eu`) |
| `DAYTONA_DISABLE_AUTO_STOP` | Daytona | No | Set `true` to disable auto-stop |
| `DAYTONA_DELETE_ON_CLOSE` | Daytona | No | Set `true` to delete sandbox on close |
| `E2B_API_KEY` | E2B | Yes | API key for E2B |
| `E2B_DOMAIN` | E2B | No | Custom E2B API domain |
| `MODAL_TOKEN_ID` | Modal | Yes | Modal API token ID |
| `MODAL_TOKEN_SECRET` | Modal | Yes | Modal API token secret |
| `RUNLOOP_API_KEY` | Runloop | Yes | Bearer token for Runloop |

---

## Detailed Usage

### Step-by-Step Guide

**1. Choose a provider and set credentials:**

```bash
# Example: using E2B
export E2B_API_KEY="e2b_xxxxxxxxxxxx"
```

**2. Run the sandbox with commands:**

```bash
python scripts/run_sandbox.py \
    --provider e2b \
    --command "python -c 'print(2+2)'" \
    --command "ls -la /workspace"
```

**3. Use interactive mode for exploration:**

```bash
python scripts/run_sandbox.py --provider e2b --interactive
```

**4. Reattach to an existing sandbox:**

```bash
python scripts/run_sandbox.py --provider daytona --session-id my-session --attach
```

### Provider Differences

| Feature | Daytona | E2B | Modal | Runloop |
|---------|---------|-----|-------|---------|
| Execution model | HTTP action server | Direct SDK | HTTP action server | HTTP action server |
| IPython support | Via action server | Native `run_code()` | Via action server | Via action server |
| File operations | Via action server | E2BFileStore wrapper | Via action server | Via action server |
| Sandbox reattach | Label-based lookup | ID cache | Object ID lookup | Name-based lookup |
| Auto-stop | Configurable (60 min) | Platform-managed | 60-min timeout | N/A |
| VSCode integration | Yes (port 4445) | No | Yes (tunnel) | Yes (tunnel) |

### Programmatic Usage

```python
from src.core.models import RuntimeConfig, SandboxConfig
from src.utils.factory import create_runtime

config = RuntimeConfig(
    provider="e2b",
    sandbox=SandboxConfig(timeout=60),
)

runtime = create_runtime(config, session_id="my-session")
runtime.authenticate()
info = runtime.connect()

result = runtime.execute("echo hello")
print(result.output)  # "hello\n"

runtime.close()
```

---

## Development

### Running Tests

```bash
pip install pytest
pytest tests/ -v
```

### Adding a New Provider

1. Create `src/providers/<name>/__init__.py` and `src/providers/<name>/runtime.py`
2. Subclass `BaseRuntime` and implement all abstract methods
3. Register the provider in `src/utils/factory.py`
4. Add credential checks to `scripts/check_provider.py`

---

## References

- [OpenHands Repository](https://github.com/All-Hands-AI/OpenHands) - Original implementation
- [Daytona Documentation](https://www.daytona.io/docs)
- [E2B Documentation](https://e2b.dev/docs)
- [Modal Documentation](https://modal.com/docs)
- [Runloop Documentation](https://docs.runloop.ai)

---

## License

MIT
