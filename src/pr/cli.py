#!/usr/bin/env python3
"""
prompt-refiner - Thin prompt-refinement CLI powered by Antigravity.

Transforms vague prompts into clear, actionable prompts optimized for AI agents.
All AI intelligence comes from Antigravity (agy). prompt-refiner is intentionally a thin wrapper.
"""

import os
import sys
import argparse
import textwrap

from .input_resolver import resolve_input
from .runner import run_refinement
from .output import print_result
from .clipboard import copy_to_clipboard


DESCRIPTION = textwrap.dedent("""\
    prompt-refiner - Prompt Refiner powered by Antigravity

    Transforms vague, incomplete, or poorly-structured prompts into clear,
    actionable prompts optimized for AI coding agents.

    Intelligence comes from Antigravity (agy). prompt-refiner is a thin wrapper.
""")

EPILOG = textwrap.dedent("""\
    EXAMPLES:

      Basic usage:
        prompt-refiner "fix the login bug"

      File input:
        prompt-refiner -f rough-spec.txt
        prompt-refiner --file /path/to/prompt.txt

      Stdin / pipe:
        pbpaste | prompt-refiner
        cat notes.txt | prompt-refiner

      Refinement modes:
        prompt-refiner --minimal "fix login"       # Least invasive, preserve original wording
        prompt-refiner --deep "fix login"          # Thorough, structured output with sections
        prompt-refiner --agent "fix login"         # Optimized for AI agent execution
        prompt-refiner -p "check for bugs"         # Project-aware (uses current directory)

      Output control:
        prompt-refiner --no-copy "fix login"       # Print only, skip clipboard
        prompt-refiner --quiet "fix login"         # Output refined prompt only (no banners)
        prompt-refiner --quiet "fix login" > out.txt   # Pipe to file

      Clipboard workflow:
        pbpaste | prompt-refiner                   # Refine clipboard contents, result auto-copied

    CLIPBOARD:
      By default the refined prompt is copied to the macOS clipboard (pbcopy).
      Use --no-copy to suppress this. --quiet mode still copies unless --no-copy is set.

    ARCHITECTURE:
      prompt-refiner is intentionally a thin wrapper. It does not manage:
        - LLM API keys
        - Separate authentication
        - Its own model runtime
        - A separate agent framework
      Antigravity (agy) handles intelligence, model access, and agent execution.
""")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prompt-refiner",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Input
    parser.add_argument(
        "prompt",
        nargs="?",
        metavar="PROMPT",
        help="Raw prompt to refine (positional argument).",
    )
    parser.add_argument(
        "-f", "--file",
        metavar="FILE",
        help="Read raw prompt from a file.",
    )

    # Refinement modes (mutually exclusive)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--minimal",
        action="store_true",
        help="Minimal refinement: preserve wording, fix ambiguity only.",
    )
    mode_group.add_argument(
        "--deep",
        action="store_true",
        help="Deep refinement: add useful structure (objective, requirements, constraints).",
    )
    mode_group.add_argument(
        "--agent",
        dest="agent_mode",
        action="store_true",
        help="Agent mode: optimize prompt for AI agent execution.",
    )

    # Project mode (orthogonal to refinement modes)
    parser.add_argument(
        "-p", "--project",
        action="store_true",
        help="Project-aware mode: include current working directory context.",
    )

    # Output control
    parser.add_argument(
        "--no-copy",
        action="store_true",
        help="Do not copy the result to the clipboard.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Output only the final refined prompt. No banners or status messages.",
    )

    # Debug
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Show debug information (raw agy output, command used).",
    )

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Determine refinement mode
    if args.minimal:
        mode = "minimal"
    elif args.deep:
        mode = "deep"
    elif args.agent_mode:
        mode = "agent"
    else:
        mode = "default"

    # Resolve input (positional prompt, file, or stdin)
    try:
        raw_prompt = resolve_input(
            positional=args.prompt,
            file_path=args.file,
        )
    except SystemExit:
        raise
    except Exception as e:
        _error(str(e))
        return 1

    if not raw_prompt:
        parser.print_help()
        return 1

    user_cwd = os.getcwd()

    # Run refinement via agy
    try:
        refined = run_refinement(
            raw_prompt=raw_prompt,
            mode=mode,
            project_aware=args.project,
            user_cwd=user_cwd,
            debug=args.debug,
        )
    except Exception as e:
        _error(str(e))
        return 1

    if not refined or not refined.strip():
        _error("Refinement returned an empty response. Check that the prompt-refiner agent is configured correctly.")
        return 1

    refined = refined.strip()

    # Clipboard
    copied = False
    copy_error = None
    if not args.no_copy:
        try:
            copy_to_clipboard(refined)
            copied = True
        except Exception as e:
            copy_error = str(e)

    # Output
    print_result(
        refined=refined,
        quiet=args.quiet,
        copied=copied,
        copy_error=copy_error,
        no_copy=args.no_copy,
    )

    return 0


def _error(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    print(file=sys.stderr)
    print("Run `prompt-refiner --help` for usage information.", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
