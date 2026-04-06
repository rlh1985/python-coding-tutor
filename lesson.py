#!/usr/bin/env python3
"""
Coding Tutor Lesson Engine
Drives the local 'coding-tutor' Ollama model through a structured curriculum.

Usage:
    source ~/coding-lab/bin/activate
    python ~/coding-lab/tutor/lesson.py
"""

import json
import os
import sys
import textwrap
import requests
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.prompt import Prompt
from rich.rule import Rule
from rich import print as rprint

# ── Config ────────────────────────────────────────────────────────────────────

OLLAMA_URL    = "http://localhost:11434/api/generate"
MODEL_NAME    = "coding-tutor"
TUTOR_DIR              = os.path.dirname(os.path.abspath(__file__))
CURRICULUM             = os.path.join(TUTOR_DIR, "curriculum.json")
GENERATED_CURRICULUM   = os.path.join(TUTOR_DIR, "generated_curriculum.json")
TARGET_REPO_FILE       = os.path.join(TUTOR_DIR, "target_repo.json")
PROGRESS_FILE          = os.path.join(TUTOR_DIR, "progress.json")

console = Console()

# ── Ollama API ─────────────────────────────────────────────────────────────────

def ask_model(prompt: str) -> str:
    """Send a prompt to the coding-tutor model and return the response text."""
    try:
        resp = requests.post(OLLAMA_URL, json={
            "model": MODEL_NAME,
            "prompt": prompt,
            "stream": False,
        }, timeout=120)
        resp.raise_for_status()
        return resp.json()["response"].strip()
    except requests.exceptions.ConnectionError:
        console.print("[red]Error: Cannot connect to Ollama. Is it running? Try: systemctl status ollama[/red]")
        sys.exit(1)
    except Exception as e:
        console.print(f"[red]Error talking to model: {e}[/red]")
        sys.exit(1)

# ── Progress ───────────────────────────────────────────────────────────────────

def load_progress() -> dict:
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE) as f:
            return json.load(f)
    return {"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0}

def save_progress(state: dict):
    with open(PROGRESS_FILE, "w") as f:
        json.dump(state, f, indent=2)

def load_curriculum() -> list:
    """Load the active curriculum — generated one takes priority over built-in."""
    path = GENERATED_CURRICULUM if os.path.exists(GENERATED_CURRICULUM) else CURRICULUM
    with open(path) as f:
        return json.load(f)["topics"]

def load_target_repo() -> dict | None:
    """Return target repo metadata if a generated curriculum is active."""
    if os.path.exists(TARGET_REPO_FILE):
        with open(TARGET_REPO_FILE) as f:
            return json.load(f)
    return None

def is_generated_curriculum() -> bool:
    return os.path.exists(GENERATED_CURRICULUM)

# ── Display helpers ────────────────────────────────────────────────────────────

def show_header(topic_title: str, step_num: int, total_steps: int):
    console.print()
    console.print(Rule(f"[bold cyan]{topic_title}[/bold cyan]  —  Step {step_num} of {total_steps}", style="cyan"))

def show_response(text: str):
    console.print(Panel(Markdown(text), border_style="blue", padding=(1, 2)))

def show_exercise(exercise: str):
    console.print()
    console.print(Panel(
        f"[bold yellow]Exercise[/bold yellow]\n\n{exercise}\n\n"
        "[dim]Type your answer below. You can write code, explain in words, or both.[/dim]",
        border_style="yellow",
        padding=(1, 2)
    ))

def show_result(grade: str, feedback: str):
    colour = {"PASS": "green", "PARTIAL": "yellow", "FAIL": "red"}.get(grade, "white")
    console.print(Panel(
        f"[bold {colour}]{grade}[/bold {colour}]\n\n{feedback}",
        border_style=colour,
        padding=(1, 2)
    ))

def ask_understanding() -> str:
    """Ask if the student understood. Returns 'yes', 'no', or 'more'."""
    console.print()
    rprint("[bold]Did you understand that?[/bold]  [dim](yes / no / more)[/dim]")
    while True:
        answer = Prompt.ask("  Your answer").strip().lower()
        if answer in ("yes", "y"):
            return "yes"
        if answer in ("no", "n"):
            return "no"
        if answer in ("more", "m"):
            return "more"
        rprint("[yellow]Please type yes, no, or more.[/yellow]")

def get_exercise_answer(exercise: str) -> str:
    show_exercise(exercise)
    console.print("[dim]Type your answer, then press Enter twice when done:[/dim]\n")
    lines = []
    while True:
        line = input()
        if line == "" and lines and lines[-1] == "":
            break
        lines.append(line)
    return "\n".join(lines).strip()

# ── Prompt builders ────────────────────────────────────────────────────────────

def teaching_prompt(topic_title: str, step_num: int, total_steps: int, step_desc: str) -> str:
    return textwrap.dedent(f"""
        We are on step {step_num} of {total_steps} for the topic "{topic_title}".

        Your task for this step: {step_desc}

        Rules:
        - Stay focused on this one concept only. Do not jump ahead.
        - Keep it short — 3 to 6 sentences plus a code example if relevant.
        - Format your response in Markdown. Always wrap code in ```python code fences.
        - Do NOT end by asking if the student understands. That will be handled separately.
    """).strip()

def reexplain_prompt(topic_title: str, step_num: int, step_desc: str) -> str:
    return textwrap.dedent(f"""
        The student did not understand step {step_num} of "{topic_title}": {step_desc}

        Try a completely different angle or analogy. Keep it short and concrete.
        Format your response in Markdown. Always wrap code in ```python code fences.
        Do NOT ask if they understand at the end.
    """).strip()

def deeper_prompt(topic_title: str, step_num: int, step_desc: str) -> str:
    return textwrap.dedent(f"""
        The student wants more detail on step {step_num} of "{topic_title}": {step_desc}

        Give a deeper explanation — more examples, edge cases, or a different perspective.
        Keep it focused on this one concept.
        Format your response in Markdown. Always wrap code in ```python code fences.
        Do NOT ask if they understand at the end.
    """).strip()

def grading_prompt(exercise: str, student_answer: str) -> str:
    return textwrap.dedent(f"""
        You are grading a beginner's coding exercise.

        Exercise: {exercise}

        Student's answer:
        ```python
        {student_answer}
        ```

        Instructions:
        - Reply with exactly PASS, PARTIAL, or FAIL on the very first line (nothing else on that line).
        - Then give 2-4 sentences of encouraging feedback in Markdown: what was correct and, if not PASS, what to improve.
        - If referencing code in your feedback, use `inline code` or ```python code fences.
        - If FAIL, mention specifically which concept to review.
        - Be kind and encouraging. Mistakes are part of learning.
    """).strip()

# ── State machine phases ───────────────────────────────────────────────────────

def run_teaching(topics: list, state: dict) -> dict:
    topic = topics[state["topic_index"]]
    step_idx = state["step_index"]
    steps = topic["steps"]
    total = len(steps)
    step_num = step_idx + 1

    show_header(topic["title"], step_num, total)

    prompt = teaching_prompt(topic["title"], step_num, total, steps[step_idx])
    console.print("\n[dim]Thinking...[/dim]")
    response = ask_model(prompt)
    show_response(response)

    answer = ask_understanding()

    if answer == "yes":
        # Advance to next step or move to exercise
        next_step = step_idx + 1
        if next_step >= total:
            state["phase"] = "exercise"
            state["step_index"] = total  # past end
            state["retries"] = 0
        else:
            state["step_index"] = next_step
            state["phase"] = "teaching"
            state["retries"] = 0

    elif answer == "no":
        # Re-explain same step
        console.print("\n[dim]Let me try a different approach...[/dim]")
        re_prompt = reexplain_prompt(topic["title"], step_num, steps[step_idx])
        re_response = ask_model(re_prompt)
        show_response(re_response)
        state["retries"] = state.get("retries", 0) + 1
        # Stay on same step, same phase

    elif answer == "more":
        # Deeper explanation then re-ask
        console.print("\n[dim]Going deeper...[/dim]")
        deep_prompt = deeper_prompt(topic["title"], step_num, steps[step_idx])
        deep_response = ask_model(deep_prompt)
        show_response(deep_response)
        state["retries"] = state.get("retries", 0) + 1

    save_progress(state)
    return state

def run_exercise(topics: list, state: dict) -> dict:
    topic = topics[state["topic_index"]]

    console.print()
    console.print(Rule(f"[bold yellow]{topic['title']}[/bold yellow]  —  Exercise", style="yellow"))

    answer = get_exercise_answer(topic["exercise"])

    if not answer:
        rprint("[yellow]No answer entered. Try again.[/yellow]")
        return state

    console.print("\n[dim]Grading your answer...[/dim]")
    grade_prompt = grading_prompt(topic["exercise"], answer)
    grade_response = ask_model(grade_prompt)

    # Parse grade from first line
    lines = grade_response.strip().splitlines()
    grade = lines[0].strip().upper() if lines else "FAIL"
    feedback = "\n".join(lines[1:]).strip() if len(lines) > 1 else grade_response

    if grade not in ("PASS", "PARTIAL", "FAIL"):
        # Model didn't follow the format — treat as partial
        grade = "PARTIAL"
        feedback = grade_response

    show_result(grade, feedback)

    if grade == "PASS":
        next_topic = state["topic_index"] + 1
        if next_topic >= len(topics):
            console.print(Panel(
                "[bold green]You've completed the entire curriculum! Amazing work.[/bold green]\n\n"
                "You've learned: variables, data types, print/input, conditionals, lists, loops, and functions.\n"
                "You're ready to start building real programs.",
                border_style="green", padding=(1, 2)
            ))
            # Reset to start
            state = {"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0}
        else:
            rprint(f"\n[bold green]Moving on to: {topics[next_topic]['title']}[/bold green]")
            state["topic_index"] = next_topic
            state["step_index"] = 0
            state["phase"] = "teaching"
            state["retries"] = 0

    elif grade == "PARTIAL":
        # Retry the exercise
        state["retries"] = state.get("retries", 0) + 1
        state["phase"] = "exercise"

    elif grade == "FAIL":
        # Step back 3 steps
        go_back = max(0, state["step_index"] - 3) if state["step_index"] > 0 else 0
        # step_index is at end-of-steps when in exercise phase
        total = len(topic["steps"])
        go_back = max(0, total - 3)
        rprint(f"\n[yellow]Let's review a few steps before trying the exercise again.[/yellow]")
        state["step_index"] = go_back
        state["phase"] = "teaching"
        state["retries"] = 0

    save_progress(state)
    return state

# ── Main loop ──────────────────────────────────────────────────────────────────

def main():
    console.print(Panel(
        "[bold cyan]Python Coding Tutor[/bold cyan]\n\n"
        "We'll go step by step. After each explanation:\n"
        "  [bold]yes[/bold]  → move forward\n"
        "  [bold]no[/bold]   → I'll explain it differently\n"
        "  [bold]more[/bold] → I'll go deeper\n\n"
        "Press [bold]Ctrl+C[/bold] at any time to stop. Your progress is saved automatically.",
        border_style="cyan",
        padding=(1, 2)
    ))

    topics = load_curriculum()
    state = load_progress()

    # Validate state against curriculum
    if state["topic_index"] >= len(topics):
        state = {"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0}
        save_progress(state)

    topic = topics[state["topic_index"]]
    rprint(f"\n[dim]Resuming: [bold]{topic['title']}[/bold], "
           f"step {state['step_index'] + 1 if state['phase'] == 'teaching' else 'exercise'}"
           f"[/dim]\n")

    try:
        while True:
            if state["phase"] == "teaching":
                state = run_teaching(topics, state)
            elif state["phase"] == "exercise":
                state = run_exercise(topics, state)
            else:
                state["phase"] = "teaching"

    except KeyboardInterrupt:
        console.print("\n\n[dim]Progress saved. See you next time![/dim]\n")
        sys.exit(0)

if __name__ == "__main__":
    main()
