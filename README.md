# prompt-refiner - Prompt Refiner CLI

A thin local terminal tool that transforms vague, incomplete, or poorly-structured prompts into clear, actionable prompts optimized for AI coding agents.

**All AI intelligence comes from Antigravity (`agy`). `prompt-refiner` is an intentionally thin wrapper.**

---

## Architecture

```
Raw user input
      ↓
prompt-refiner CLI (Python, stdlib only)
      ↓
agy --print --output-format json --agent prompt-refiner --dangerously-skip-permissions
      ↓
prompt-refiner agent (Antigravity)
      ↓
Configured model
      ↓
JSON response: {"status":"SUCCESS","response":"...refined prompt..."}
      ↓
Defensive sanitization (strips preambles, wrapper code fences, trailing chat notes)
      ↓
Copy clean refined prompt to macOS clipboard + print to terminal
```

`prompt-refiner` does **not** manage:
- LLM API keys
- Separate authentication
- Its own model runtime
- A separate agent framework

---

## Installation & Setup

The tool installs a binary into `~/.local/bin/prompt-refiner`.

```bash
# Verify it's in PATH
which prompt-refiner
prompt-refiner --help
```

---

## Basic Usage

```bash
prompt-refiner "fix the login bug"
```

Output:
```
✓ Refined and copied to clipboard

### Task: Investigate and Fix User Login Issues

#### Objective
Identify the root cause of login failures and implement a robust fix...
```

---

## Input Modes

### 1. Direct prompt

```bash
prompt-refiner "fix login"
```

### 2. File input

```bash
prompt-refiner -f prompt.txt
prompt-refiner --file /path/to/rough-spec.txt
```

### 3. Stdin / pipe

```bash
pbpaste | prompt-refiner
cat notes.txt | prompt-refiner
printf "make auth secure" | prompt-refiner
```

**Clipboard workflow:**
```bash
# Copy rough idea → refine → paste refined prompt
pbpaste | prompt-refiner     # result auto-copied back to clipboard
```

---

## Refinement Modes

| Flag | Mode | Description |
|------|------|-------------|
| *(none)* | default | Standard refinement: clear structure, actionable steps, concise |
| `--minimal` | minimal | Least invasive; preserve original wording, fix obvious issues only |
| `--deep` | deep | Thorough; detailed breakdown (Objective, Context, Scope, Constraints, Acceptance Criteria) |
| `--agent` | agent | Strongest; optimizes for AI agent execution (Task Objective, Actionable Steps, Validation Criteria) |
| `-p` / `--project` | project-aware | Includes current directory context |

### Mode examples

```bash
prompt-refiner --minimal "fix login"
prompt-refiner --deep "make auth secure"
prompt-refiner --agent "check the app for bugs"
prompt-refiner -p "check this project for bugs"
```

---

## Output Control

```bash
prompt-refiner --no-copy "fix login"    # Print result, skip clipboard
prompt-refiner --quiet "fix login"      # Print only the refined prompt (no banner)
prompt-refiner --quiet "fix login" > out.txt   # Pipe to file
```

---

## Clipboard Behavior

- By default, the refined prompt is automatically copied to the macOS clipboard using `pbcopy`.
- Only the sanitized, final refined prompt is copied — **no preambles, wrapper code fences, trailing chat notes, or ANSI codes**.
- Use `--no-copy` to suppress clipboard modification.
- `--quiet` mode still copies unless `--no-copy` is also set.
