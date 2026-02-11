#!/usr/bin/env python3
"""
Launch a cloud sandbox, execute commands, and clean up.

This is the main entry point for running the Third-Party Runtime
Integration workflow.  It reads a YAML config file, authenticates
with the chosen provider, provisions a sandbox, runs one or more
commands, and shuts everything down.

Usage:
    python scripts/run_sandbox.py --config config/default.yaml
    python scripts/run_sandbox.py --config config/default.yaml --provider e2b
    python scripts/run_sandbox.py --config config/default.yaml --command "echo hello"
    python scripts/run_sandbox.py --help
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Ensure the project root is on sys.path so ``src`` is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.config_loader import load_config
from src.utils.factory import create_runtime

logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--config",
        type=str,
        default="config/default.yaml",
        help="Path to the YAML configuration file (default: config/default.yaml)",
    )
    parser.add_argument(
        "--provider",
        type=str,
        choices=["daytona", "e2b", "modal", "runloop"],
        default=None,
        help="Override the provider set in the config file",
    )
    parser.add_argument(
        "--session-id",
        type=str,
        default="default",
        help="Unique session identifier (default: 'default')",
    )
    parser.add_argument(
        "--attach",
        action="store_true",
        help="Attach to an existing sandbox instead of creating a new one",
    )
    parser.add_argument(
        "--command",
        type=str,
        action="append",
        help="Shell command(s) to execute inside the sandbox (repeatable)",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Drop into an interactive command loop after setup",
    )
    return parser.parse_args()


def interactive_loop(runtime) -> None:
    """Simple REPL for executing commands in the sandbox."""
    print("\nInteractive sandbox session. Type 'exit' or 'quit' to stop.\n")
    while True:
        try:
            cmd = input("sandbox> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if cmd.lower() in ("exit", "quit"):
            break
        if not cmd:
            continue
        result = runtime.execute(cmd)
        print(result.output)
        if result.exit_code != 0:
            print(f"[exit code: {result.exit_code}]")


def main() -> None:
    args = parse_args()

    # Load configuration
    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = PROJECT_ROOT / config_path
    config = load_config(config_path)

    # Allow CLI override of the provider
    if args.provider:
        config.provider = args.provider

    logger.info("Using provider: %s", config.provider)

    # Create and initialise the runtime
    runtime = create_runtime(
        config=config,
        session_id=args.session_id,
        attach_to_existing=args.attach,
    )

    try:
        # Step 1: Authenticate
        logger.info("Authenticating with %s...", config.provider)
        runtime.authenticate()

        # Step 2: Connect (create or attach to sandbox)
        logger.info("Connecting to sandbox...")
        info = runtime.connect()
        logger.info("Sandbox ready: %s", info)

        # Step 3: Execute commands
        commands = args.command or []
        for cmd in commands:
            logger.info("Executing: %s", cmd)
            result = runtime.execute(cmd)
            print(result.output)
            if not result.success:
                logger.warning("Command exited with code %d", result.exit_code)

        # Step 4 (optional): Interactive mode
        if args.interactive:
            interactive_loop(runtime)

    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception:
        logger.exception("Runtime error")
        sys.exit(1)
    finally:
        # Step 5: Cleanup
        logger.info("Shutting down sandbox...")
        runtime.close()
        logger.info("Done.")


if __name__ == "__main__":
    main()
