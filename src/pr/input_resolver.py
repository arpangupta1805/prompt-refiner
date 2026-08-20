"""
Input resolution for prompt-refiner.

Precedence & Resolution:
  1. Positional prompt argument (highest priority)
  2. --file argument
  3. stdin (piped input)

Ambiguous combinations:
  - If both a positional prompt AND --file are passed, reject as ambiguous.
  - If --file is passed and stdin has data, reject as ambiguous.
  - If positional argument is provided, it takes precedence over stdin if stdin is empty/open,
    or if explicit stdin is piped alongside a positional argument, reject.
"""

import os
import sys
import select
from typing import Optional


def _stdin_has_data() -> bool:
    """Check if stdin actually has data ready to read without blocking."""
    if sys.stdin.isatty():
        return False
    try:
        r, _, _ = select.select([sys.stdin], [], [], 0.0)
        return bool(r)
    except Exception:
        return False


def resolve_input(
    positional: Optional[str],
    file_path: Optional[str],
) -> Optional[str]:
    """
    Resolve the raw prompt from available input sources.

    Returns the raw prompt string, or None if no input is available.
    Raises ValueError for invalid/ambiguous input combinations.
    """
    has_positional = positional is not None and positional.strip() != ""
    has_file = file_path is not None
    has_piped_data = _stdin_has_data()

    # Reject ambiguous combination: positional + file
    if has_positional and has_file:
        raise ValueError(
            "Ambiguous input: both a positional prompt and --file were provided.\n"
            "  Use one input source at a time:\n"
            "    prompt-refiner \"your prompt\"\n"
            "    prompt-refiner -f prompt.txt\n"
            "    pbpaste | prompt-refiner"
        )

    # Reject ambiguous combination: file + piped stdin data
    if has_file and has_piped_data:
        raise ValueError(
            "Ambiguous input: both --file and piped stdin data were provided.\n"
            "  Use one input source at a time."
        )

    # Reject ambiguous combination: positional + piped stdin data
    if has_positional and has_piped_data:
        raise ValueError(
            "Ambiguous input: both a positional prompt and piped stdin data were provided.\n"
            "  Use one input source at a time."
        )

    # Positional argument
    if has_positional:
        return positional.strip()

    # File input
    if has_file:
        return _read_file(file_path)

    # Piped stdin data
    if has_piped_data:
        return _read_stdin()

    # Fallback if stdin is not a tty and no positional/file was given
    if not sys.stdin.isatty():
        try:
            content = sys.stdin.read().strip()
            if content:
                return content
        except Exception:
            pass

    return None


def _read_file(file_path: str) -> str:
    """Read and validate a prompt file."""
    path = os.path.expanduser(file_path)

    if not os.path.exists(path):
        raise ValueError(
            f"File not found: {file_path}\n"
            "  Provide a valid path to a readable text file."
        )

    if not os.path.isfile(path):
        raise ValueError(
            f"Path is not a regular file: {file_path}"
        )

    if not os.access(path, os.R_OK):
        raise ValueError(
            f"File is not readable: {file_path}\n"
            "  Check file permissions."
        )

    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except OSError as e:
        raise ValueError(f"Could not read file {file_path}: {e}") from e

    content = content.strip()
    if not content:
        raise ValueError(
            f"File is empty: {file_path}\n"
            "  Provide a file containing the prompt to refine."
        )

    return content


def _read_stdin() -> str:
    """Read and validate prompt from stdin."""
    try:
        content = sys.stdin.read()
    except OSError as e:
        raise ValueError(f"Could not read from stdin: {e}") from e

    content = content.strip()
    if not content:
        raise ValueError(
            "Stdin is empty.\n"
            "  Pipe a prompt into prompt-refiner, e.g.: pbpaste | prompt-refiner"
        )

    return content
