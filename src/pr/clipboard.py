"""
Clipboard support for pr.

Currently targets macOS using pbcopy.
Structured to allow cross-platform support in the future.
"""

import os
import subprocess
import sys


def copy_to_clipboard(text: str) -> None:
    """
    Copy text to the system clipboard.

    On macOS, uses pbcopy.
    Raises RuntimeError if copying fails.
    """
    platform = sys.platform

    if platform == "darwin":
        _copy_macos(text)
    else:
        raise RuntimeError(
            f"Clipboard support is not yet implemented for platform: {platform}\n"
            "Use --no-copy to suppress this error."
        )


def _copy_macos(text: str) -> None:
    """Copy text to clipboard using pbcopy (macOS)."""
    try:
        result = subprocess.run(
            ["pbcopy"],
            input=text,
            text=True,
            capture_output=True,
            timeout=5,
        )
        if result.returncode != 0:
            stderr = result.stderr.strip()
            raise RuntimeError(
                f"pbcopy failed (exit code {result.returncode})"
                + (f": {stderr}" if stderr else "")
            )
    except FileNotFoundError:
        raise RuntimeError(
            "pbcopy not found. Ensure you are running on macOS."
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("pbcopy timed out.")
