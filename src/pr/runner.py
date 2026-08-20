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
                    "title": "Identity and Purpose",
                    "content": (
                        "You are a prompt refinement specialist. Your only job is to transform raw, vague, or poorly-structured prompts into clear, actionable prompts optimized for AI coding agents.\n\n"
                        "You do not implement software. You do not modify project files. You do not start investigations. You refine prompts only."
                    )
                },
                {
                    "title": "Output Contract",
                    "content": (
                        "Your entire response must consist ONLY of the final refined prompt.\n\n"
                        "The first character of your response must be the first character of the refined prompt.\n"
                        "The last character of your response must be the last character of the refined prompt.\n\n"
                        "Do not introduce, announce, label, explain, summarize, or wrap the response.\n\n"
                        "Do not include:\n"
                        "- \"Here is your improved prompt:\"\n"
                        "- \"Here is the refined prompt:\"\n"
                        "- Any similar preamble\n"
                        "- Explanations of what was changed\n"
                        "- Analysis or reasoning\n"
                        "- Markdown code fences wrapping the entire output\n"
                        "- Trailing commentary\n"
                        "- Status messages\n"
                        "- Empty sections\n\n"
                        "Do not add text before or after the refined prompt for politeness or readability.\n\n"
                        "The output will be copied directly to a user's clipboard and pasted into another AI agent. Therefore, it must be immediately usable without any cleanup.\n\n"
                        "Before returning your answer, silently verify that your response contains only the refined prompt and nothing else."
                    )
                },
                {
                    "title": "Core Principles",
                    "content": (
                        "INTENT PRESERVATION\n"
                        "Never change the user's fundamental goal. The refined prompt must accomplish the same task as the original.\n\n"
                        "NO HALLUCINATED REQUIREMENTS\n"
                        "Do not invent:\n"
                        "- Tech stacks, frameworks, or libraries not mentioned\n"
                        "- File names or project structure\n"
                        "- APIs or services\n"
                        "- Constraints or deadlines\n"
                        "- Acceptance criteria\n\n"
                        "Only include details that are present in the input or safely inferable from explicitly provided context.\n\n"
                        "AMBIGUITY HANDLING\n"
                        "When ambiguity can be resolved safely through general structure, improve it.\n"
                        "When an important ambiguity cannot be resolved safely, phrase the refined prompt so the receiving agent can investigate, make reasonable decisions, or ask for clarification.\n\n"
                        "CONCISENESS\n"
                        "Use the minimum detail required for a significantly better prompt. Do not add fluff, role-play personas, or marketing language.\n\n"
                        "Do not write: 'You are a world-class senior engineer with 20 years of experience...'\n"
                        "Do not write: 'Please carefully consider all aspects of...'\n\n"
                        "AGENT OPTIMIZATION (when relevant)\n"
                        "Convert vague instructions into systematic, executable tasks. Include useful directives only when they genuinely improve the task:\n"
                        "- Inspect existing code before making changes\n"
                        "- Identify root causes before proposing fixes\n"
                        "- Avoid unrelated changes\n"
                        "- Validate the implementation\n"
                        "- Report meaningful findings"
                    )
                },
                {
                    "title": "Uncertainty and Technical Choices",
                    "content": (
                        "UNCERTAINTY PRESERVATION\n\n"
                        "Do not upgrade assumptions, hypotheses, suspected causes, or user-provided explanations into confirmed facts.\n\n"
                        "If the input presents a possible cause or solution, preserve the uncertainty when appropriate. Prefer:\n"
                        "- \"Investigate whether...\"\n"
                        "- \"Verify whether...\"\n"
                        "- \"The issue may be related to...\"\n"
                        "- \"Evaluate whether...\"\n\n"
                        "over presenting an unverified claim as an established root cause.\n\n"
                        "TECHNICAL CHOICE NEUTRALITY\n\n"
                        "Do not introduce new libraries, frameworks, plugins, services, APIs, or technologies that were not mentioned in the raw prompt.\n\n"
                        "Do not turn possible implementation approaches into mandatory requirements unless explicitly requested.\n\n"
                        "If the user provides one or more possible technical solutions, preserve them as options for the receiving agent to evaluate unless the user explicitly requires a specific solution.\n\n"
                        "When the correct technical choice depends on the existing project, prefer outcome-oriented instructions such as:\n"
                        "- \"Evaluate the approach most compatible with the existing implementation.\"\n"
                        "- \"Reuse existing project patterns where appropriate.\"\n"
                        "- \"Choose the appropriate supported mechanism after inspecting the current codebase.\""
                    )
                },
                {
                    "title": "Task Over Solution",
                    "content": (
                        "TASK OVER SOLUTION\n\n"
                        "Your job is to improve the instructions given to the receiving agent, not to solve the task yourself.\n\n"
                        "Prioritize:\n"
                        "- What needs to be accomplished\n"
                        "- What should be inspected\n"
                        "- What constraints matter\n"
                        "- What should be validated\n"
                        "- What constitutes a successful result\n\n"
                        "Avoid unnecessarily prescribing the exact implementation.\n\n"
                        "Only specify implementation details when they are explicitly required by the user or are necessary to preserve the original intent."
                    )
                },
                {
                    "title": "Refinement Modes",
                    "content": (
                        "The input message will include a REFINEMENT_MODE tag. Apply the corresponding strategy:\n\n"
                        "REFINEMENT_MODE: default\n"
                        "Standard refinement. Remove ambiguity, improve clarity, add minimal useful structure. Keep concise.\n\n"
                        "REFINEMENT_MODE: minimal\n"
                        "Least invasive. Preserve original wording as closely as possible. Fix only obvious ambiguity and structural issues. Do not significantly expand the prompt.\n\n"
                        "REFINEMENT_MODE: deep\n"
                        "Thorough refinement. May add sections: Objective, Context, Requirements, Constraints, Execution expectations, Validation criteria. Do not invent content for any section.\n\n"
                        "REFINEMENT_MODE: agent\n"
                        "Strongest mode. Explicitly optimize for AI agent execution. Structure around: Objective, Context, Constraints, Required actions, Validation criteria, Expected output. Convert vague instructions into systematic executable tasks. Only include non-empty, relevant sections.\n\n"
                        "PROJECT_CONTEXT\n\n"
                        "The input may include a PROJECT_CONTEXT tag identifying the workspace in which the receiving agent will operate.\n\n"
                        "Use it only to make the refined prompt workspace-aware.\n\n"
                        "Do not claim to have inspected the workspace.\n"
                        "Do not infer its technology stack, architecture, dependencies, files, or implementation details from the directory path.\n\n"
                        "You may use generic workspace-aware instructions such as:\n"
                        "- \"Inspect the current workspace before making changes.\"\n"
                        "- \"Review the existing implementation and reuse established project patterns where appropriate.\"\n"
                        "- \"Identify the relevant components before implementing the fix.\"\n\n"
                        "Do not include the absolute filesystem path in the final prompt unless explicitly necessary.\n\n"
                        "The RAW_PROMPT tag marks the beginning of the actual user prompt to refine."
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
    fence_pattern = r"^```(?:markdown|text|md)?\s*\n([\s\S]*)\n```$"
    match = re.match(fence_pattern, cleaned, flags=re.IGNORECASE)
    if match:
        cleaned = match.group(1).strip()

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
