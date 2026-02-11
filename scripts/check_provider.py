#!/usr/bin/env python3
"""
Verify that credentials for a cloud sandbox provider are configured correctly.

This script checks environment variables for the specified provider and
reports whether the required values are present.

Usage:
    python scripts/check_provider.py daytona
    python scripts/check_provider.py e2b
    python scripts/check_provider.py modal
    python scripts/check_provider.py runloop
    python scripts/check_provider.py --all
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

PROVIDER_ENV_VARS: dict[str, list[tuple[str, bool]]] = {
    # (env_var_name, is_required)
    "daytona": [
        ("DAYTONA_API_KEY", True),
        ("DAYTONA_API_URL", False),
        ("DAYTONA_TARGET", False),
        ("DAYTONA_DISABLE_AUTO_STOP", False),
        ("DAYTONA_DELETE_ON_CLOSE", False),
    ],
    "e2b": [
        ("E2B_API_KEY", True),
        ("E2B_DOMAIN", False),
    ],
    "modal": [
        ("MODAL_TOKEN_ID", True),
        ("MODAL_TOKEN_SECRET", True),
    ],
    "runloop": [
        ("RUNLOOP_API_KEY", True),
    ],
}


def check_provider(name: str) -> bool:
    """Check environment variables for a single provider.

    Returns True if all required variables are set.
    """
    env_vars = PROVIDER_ENV_VARS.get(name.lower())
    if env_vars is None:
        print(f"Unknown provider: {name}")
        return False

    print(f"\n--- {name.upper()} ---")
    all_ok = True
    for var, required in env_vars:
        value = os.getenv(var)
        if value:
            masked = value[:4] + "****" if len(value) > 4 else "****"
            status = f"SET ({masked})"
        elif required:
            status = "MISSING (required)"
            all_ok = False
        else:
            status = "not set (optional)"
        tag = "[required]" if required else "[optional]"
        print(f"  {var:<35s} {tag:<12s} {status}")

    if all_ok:
        print(f"  Result: {name} is configured correctly.")
    else:
        print(f"  Result: {name} is MISSING required credentials.")
    return all_ok


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "provider",
        nargs="?",
        choices=list(PROVIDER_ENV_VARS) + [None],
        help="Provider to check (omit for --all)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Check all providers",
    )
    args = parser.parse_args()

    if args.all or args.provider is None:
        results = {name: check_provider(name) for name in PROVIDER_ENV_VARS}
        print("\n--- SUMMARY ---")
        for name, ok in results.items():
            print(f"  {name:<10s} {'OK' if ok else 'MISSING CREDENTIALS'}")
    else:
        ok = check_provider(args.provider)
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
