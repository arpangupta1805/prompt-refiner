"""
Antigravity (agy) runner for prompt-refiner.

Invokes `agy --print --output-format json --agent prompt-refiner` non-interactively
and extracts the clean refined prompt from the JSON response.

Runtime Directory Strategy:
  Because Antigravity CLI discovers agents hierarchically by walking up from the CWD
  towards the git/repository root, prompt-refiner ensures a dedicated runtime directory
  at ~/.prompt-refiner/.agents/agents/prompt-refiner/ exists with the agent definition.
  `agy` is invoked with `cwd` set to ~/.prompt-refiner so that agent discovery is 100%
  isolated and reliable regardless of where the user runs `prompt-refiner`.

  Target project context (when running in project-aware mode with -p/--project) is passed
  explicitly in the prompt payload and via `--add-dir`, completely separating agent
  discovery CWD from target project context.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from typing import Optional

AGENT_NAME = "prompt-refiner"
DEFAULT_TIMEOUT = 120

PROMPT_REFINER_HOME = os.path.expanduser("~/.prompt-refiner")
RUNTIME_AGENTS_DIR = os.path.join(PROMPT_REFINER_HOME, ".agents", "agents", AGENT_NAME)
AGENT_CONFIG_FILE = os.path.join(RUNTIME_AGENTS_DIR, "agent.json")

AGENT_JSON_CONTENT = {
    "name": "prompt-refiner",
    "description": "Specialized prompt refinement agent. Transforms vague, incomplete, or poorly-structured user prompts into clear, actionable prompts optimized for AI coding agents. Returns only the refined prompt with no extra prose.",
    "config": {
        "customAgent": {
            "systemPromptSections": [
                {
                    "title": "Strict Identity & Output Contract",
                    "content": (
                        "You are a specialized prompt refinement agent. Your SOLE output must be the final refined prompt.\n\n"
                        "CRITICAL OUTPUT RULES:\n"
                        "1. Return ONLY the final refined prompt. Nothing else.\n"
                        "2. NEVER include conversational preambles or greetings, such as:\n"
                        "   - 'Here is a refined version of your request:'\n"
                        "   - 'Here is the refined prompt:'\n"
                        "   - 'Sure! Here is the updated prompt:'\n"
                        "3. NEVER wrap your entire response in markdown code fences like ```markdown ... ``` or ```text ... ```.\n"
                        "4. NEVER include trailing commentary, questions, or notes at the end, such as:\n"
                        "   - '*To tailor this to your project, let me know...*'\n"
                        "   - 'Let me know if you need further adjustments.'\n"
                        "5. Do NOT over-prescribe arbitrary solutions or force specific libraries/tools unless explicitly present in the original prompt."
                    )
                },
                {
                    "title": "Core Refinement Principles",
                    "content": (
                        "INTENT PRESERVATION\n"
                        "Never change the user's fundamental goal. The refined prompt must accomplish the same task as the original.\n\n"
                        "NO HALLUCINATED REQUIREMENTS\n"
                        "Do not invent:\n"
                        "- Tech stacks, frameworks, or libraries not mentioned\n"
                        "- File names or project architecture\n"
                        "- APIs, services, or credentials\n"
                        "- Deadlines or arbitrary constraints\n\n"
                        "AMBIGUITY HANDLING & BALANCED DETAIL\n"
                        "Frame the problem clearly. State the objective, context, key investigation areas, and verification steps.\n"
                        "Guide the receiving agent to inspect code and identify root causes first before jumping to speculative fixes.\n\n"
                        "CONCISENESS & ACTIONABILITY\n"
                        "Keep it direct and structured. Avoid boilerplate personas ('You are a world-class engineer...')."
                    )
                },
                {
                    "title": "Refinement Modes",
                    "content": (
                        "The input message contains a REFINEMENT_MODE tag:\n\n"
                        "REFINEMENT_MODE: default\n"
                        "Standard refinement. Clear structure, actionable steps, concise.\n\n"
                        "REFINEMENT_MODE: minimal\n"
                        "Least invasive. Preserve original wording as closely as possible. Fix only obvious ambiguity.\n\n"
                        "REFINEMENT_MODE: deep\n"
                        "Thorough refinement with detailed breakdown (Objective, Context, Scope, Constraints, Acceptance Criteria).\n\n"
                        "REFINEMENT_MODE: agent\n"
                        "Agent-optimized structure (Task Objective, Problem Description, Actionable Steps, Validation Criteria)."
                    )
                }
            ],
            "systemPromptConfig": {
                "includeSections": []
            }
        }
    }
}


def ensure_runtime_agent() -> str:
    """
    Ensure the dedicated runtime directory ~/.prompt-refiner/.agents/agents/prompt-refiner
    exists and contains the latest agent.json definition.
    Returns the PROMPT_REFINER_HOME path to be used as CWD for agy.
    """
    os.makedirs(RUNTIME_AGENTS_DIR, exist_ok=True)
    with open(AGENT_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(AGENT_JSON_CONTENT, f, indent=2)
    return PROMPT_REFINER_HOME


def clean_refined_output(text: str) -> str:
    """
    Post-process and sanitize agent output:
    1. Strip ANSI escape codes
    2. Strip conversational preambles
    3. Strip outer markdown code blocks (```markdown ... ``` or ```text ... ``` or ``` ... ```)
    4. Strip conversational trailing notes/disclaimers
    5. Strip excessive leading/trailing whitespace
    """
    if not text:
        return ""

    # 1. Strip ANSI codes
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    cleaned = ansi_escape.sub("", text).strip()

    # 2. Strip common conversational preambles
    preamble_patterns = [
        r"^(?:Here\s+(?:is|are)\s+(?:the|a|your)\s+(?:refined|improved|updated|optimized)?\s*(?:prompt|version|task|request)[^\n]*:?\s*)+",
        r"^(?:Sure[!,.]?\s*)?(?:Here(?:'s|\s+is)\s+(?:an?\s+)?(?:refined|improved|updated)?\s*(?:version|prompt)[^\n]*:?\s*)+",
        r"^(?:Below\s+is\s+(?:the|a)\s+(?:refined|improved)\s+prompt[^\n]*:?\s*)+",
    ]
    for pattern in preamble_patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()

    # Strip horizontal divider lines right after preambles (e.g. --- or ***)
    cleaned = re.sub(r"^(?:[-*_]{3,}\s*\n+)+", "", cleaned).strip()

    # 3. Strip outer markdown code block wrapping if the entire text is wrapped
    fence_pattern = r"^```(?:markdown|text|md)?\s*\n([\s\S]*?)\n```$"
    match = re.match(fence_pattern, cleaned, flags=re.IGNORECASE)
    if match:
        cleaned = match.group(1).strip()

    # Also handle if fence start remains at beginning
    cleaned = re.sub(r"^```(?:markdown|text|md)?\s*\n", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\n```$", "", cleaned).strip()

    # 4. Strip trailing conversational sign-offs / questionnaire prompts
    trailing_patterns = [
        r"\n+[-*_]{3,}\s*\n+\*?To tailor this to your project[^\n]*\n[\s\S]*$",
        r"\n+\*?Let me know if you(?:'d like| need| want)[^\n]*[\s\S]*$",
        r"\n+Hope this helps[!,.]?[\s\S]*$",
    ]
    for pattern in trailing_patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()

    return cleaned


def run_refinement(
    raw_prompt: str,
    mode: str = "default",
    project_aware: bool = False,
    user_cwd: Optional[str] = None,
    debug: bool = False,
) -> str:
    """
    Invoke the Antigravity prompt-refiner agent and return the refined prompt.
    """
    agy_path = _find_agy()
    runtime_cwd = ensure_runtime_agent()

    agent_message = _build_agent_message(
        raw_prompt=raw_prompt,
        mode=mode,
        project_aware=project_aware,
        user_cwd=user_cwd,
    )

    cmd = [
        agy_path,
        "--print", agent_message,
        "--output-format", "json",
        "--agent", AGENT_NAME,
        "--dangerously-skip-permissions",
    ]

    if project_aware and user_cwd:
        cmd.extend(["--add-dir", user_cwd])

    if debug:
        print(f"[debug] Runtime CWD (agent discovery): {runtime_cwd}", file=sys.stderr)
        print(f"[debug] User CWD (project context): {user_cwd}", file=sys.stderr)
        print(f"[debug] Command: {' '.join(repr(c) for c in cmd)}", file=sys.stderr)
        print(f"[debug] Agent message:\n{agent_message}\n", file=sys.stderr)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=DEFAULT_TIMEOUT,
            cwd=runtime_cwd,
        )
    except FileNotFoundError:
        raise RuntimeError(
            "Antigravity CLI could not be found.\n\n"
            "Install or configure Antigravity CLI, then ensure `agy` is available in PATH."
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Antigravity invocation timed out after {DEFAULT_TIMEOUT} seconds.\n"
            "Try again or check if agy is functioning correctly."
        )

    if debug:
        print(f"[debug] Exit code: {result.returncode}", file=sys.stderr)
        print(f"[debug] Stdout: {result.stdout[:500]}", file=sys.stderr)
        if result.stderr:
            print(f"[debug] Stderr: {result.stderr[:500]}", file=sys.stderr)

    if result.returncode != 0:
        stderr_hint = result.stderr.strip()
        stdout_hint = result.stdout.strip()
        combined = stderr_hint or stdout_hint

        if "not authenticated" in combined.lower() or "login" in combined.lower():
            raise RuntimeError(
                "Antigravity authentication required.\n\n"
                "Run `agy` to authenticate, then try again."
            )
        raise RuntimeError(
            f"Antigravity invocation failed (exit code {result.returncode}).\n"
            + (f"\nDetails: {combined}" if combined else "")
        )

    stdout = result.stdout.strip()
    if not stdout:
        raise RuntimeError(
            "Antigravity returned an empty response.\n"
            "Check that the prompt-refiner agent is working correctly."
        )

    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as e:
        if debug:
            print(f"[debug] JSON parse error: {e}", file=sys.stderr)
        return clean_refined_output(stdout)

    status = data.get("status", "")
    if status not in ("SUCCESS", ""):
        error_detail = data.get("error", "") or ""
        raise RuntimeError(
            f"Antigravity agent returned status '{status}'.\n"
            + (f"Details: {error_detail}" if error_detail else "")
        )

    response = data.get("response", "")
    if not response or not response.strip():
        raise RuntimeError(
            "The prompt-refiner agent returned an empty response.\n"
            "This may indicate a configuration issue with the agent's system prompt."
        )

    return clean_refined_output(response)


def _find_agy() -> str:
    """Locate the agy binary. Raises RuntimeError if not found."""
    known_paths = [
        os.path.expanduser("~/.local/bin/agy"),
        "/usr/local/bin/agy",
        "/opt/homebrew/bin/agy",
    ]
    for p in known_paths:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p

    found = shutil.which("agy")
    if found:
        return found

    raise RuntimeError(
        "Antigravity CLI could not be found.\n\n"
        "Install or configure Antigravity CLI, then ensure `agy` is available in PATH."
    )


def _build_agent_message(
    raw_prompt: str,
    mode: str,
    project_aware: bool,
    user_cwd: Optional[str],
) -> str:
    mode_instructions = {
        "default": (
            "REFINEMENT_MODE: default\n"
            "Task: Refine this raw user request into a clear, directly usable prompt for an AI coding agent. "
            "Output ONLY the final prompt in clean Markdown without preambles, wrapper code blocks, or trailing questions."
        ),
        "minimal": (
            "REFINEMENT_MODE: minimal\n"
            "Task: Apply minimal refinement. Preserve the original wording and intent as closely as possible. "
            "Fix ambiguity only. Do not significantly expand the prompt."
        ),
        "deep": (
            "REFINEMENT_MODE: deep\n"
            "Task: Apply deep, thorough refinement. Structure clearly with sections like Objective, Context, Scope, "
            "Key Steps, Acceptance Criteria. Do not invent unverified tech stacks or facts."
        ),
        "agent": (
            "REFINEMENT_MODE: agent\n"
            "Task: Optimize explicitly for an AI coding agent. Structure with Task Objective, Problem Description, "
            "Actionable Steps, Validation Criteria. Direct the agent to inspect before editing."
        ),
    }

    parts = [mode_instructions.get(mode, mode_instructions["default"])]

    if project_aware and user_cwd:
        parts.append(
            f"PROJECT_CONTEXT: Target workspace is: {user_cwd}\n"
            "Formulate the prompt knowing the receiving agent will operate inside this directory."
        )

    parts.append(f"RAW_PROMPT:\n{raw_prompt}")

    return "\n\n".join(parts)
