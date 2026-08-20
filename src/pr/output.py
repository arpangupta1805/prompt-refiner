"""
Output formatting for pr.

Handles printing the refined prompt with or without status messages.
"""

import sys
from typing import Optional


def print_result(
    refined: str,
    quiet: bool = False,
    copied: bool = False,
    copy_error: Optional[str] = None,
    no_copy: bool = False,
) -> None:
    """
    Print the refined prompt to stdout.

    In quiet mode: output only the refined prompt, nothing else.
    In default mode: print a status line, then the refined prompt.
    """
    if quiet:
        print(refined)
        return

    # Status line
    if no_copy:
        status = "✓ Refined"
    elif copied:
        status = "✓ Refined and copied to clipboard"
    else:
        status = "✓ Refined"

    print(status)

    # Clipboard warning if copy failed
    if copy_error and not no_copy:
        print(f"⚠ Clipboard copy failed: {copy_error}", file=sys.stderr)

    print()
    print(refined)
