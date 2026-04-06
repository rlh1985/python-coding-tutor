#!/usr/bin/env python3
"""
FastAPI backend for the coding tutor web UI.

Run (dev):
    source ~/coding-lab/bin/activate
    cd ~/coding-lab/tutor
    uvicorn server:app --host 0.0.0.0 --port 8001 --reload

Run (prod — after `cd web && npm run build`):
    uvicorn server:app --host 0.0.0.0 --port 8001
"""
import asyncio
import json
import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import AsyncGenerator

import aiohttp
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

# ── Logging setup ──────────────────────────────────────────────────────────────

_log_path = "/tmp/tutor-debug.log"
_handler = RotatingFileHandler(_log_path, maxBytes=5 * 1024 * 1024, backupCount=5)
_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)-5s] %(message)s", datefmt="%H:%M:%S")
)
logging.basicConfig(level=logging.DEBUG, handlers=[_handler])
log = logging.getLogger("tutor")

# Import prompt builders and state helpers from lesson.py (same directory)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lesson import (
    MODEL_NAME,
    OLLAMA_URL,
    deeper_prompt,
    grading_prompt,
    is_generated_curriculum,
    load_curriculum,
    load_progress,
    load_target_repo,
    reexplain_prompt,
    save_progress,
    teaching_prompt,
)
from repo_analyzer import fetch_repo_analysis, build_code_sample, parse_github_url

# ── App setup ──────────────────────────────────────────────────────────────────

app = FastAPI(title="Coding Tutor API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://10.0.0.41:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_state_lock = asyncio.Lock()
_analysis_gen = {"n": 0}  # Generation counter for analysis cancellation

ANALYSIS_PROMPT_EXERCISE = (
    "The student is working on this exercise:\n"
    "{exercise}\n\n"
    "They have typed so far:\n"
    "```python\n"
    "{code}\n"
    "```\n"
    "Give very brief encouraging feedback (2-3 sentences max). "
    "Note any indentation or syntax errors. Do NOT give away the full answer. "
    "If referencing code, use `inline code`."
)

ANALYSIS_PROMPT_TEACHING = (
    "The student is learning Python and experimenting with code.\n"
    "They have typed:\n"
    "```python\n"
    "{code}\n"
    "```\n"
    "Give very brief feedback (2-3 sentences max). "
    "Note any indentation or syntax errors, or explain what the code does. "
    "Be beginner-friendly. If referencing code, use `inline code`."
)

CURRICULUM_GEN_PROMPT = """\
You are an expert Python curriculum designer. A complete beginner wants to learn \
Python by studying and eventually reproducing a real GitHub project.

Project: {repo_name}
Description: {description}
Detected libraries/frameworks: {frameworks}
Complexity level: {complexity_level}
Python concepts found in the code: {concepts}

Here is the actual source code from the project:
{code_sample}

Design a step-by-step learning curriculum so this beginner can understand every \
part of the project above. Start from the most basic Python concepts they will \
need, build up to the advanced ones, and tie every exercise back to this project.

Output ONLY a JSON object — no markdown fences, no explanation, just the JSON.
Use this exact structure:
{{
  "topics": [
    {{
      "id": "snake_case_id",
      "title": "Topic Title",
      "steps": [
        "Step 1 description — what to teach (2-4 sentences). Mention where this concept appears in {repo_name}.",
        "Step 2 description...",
        "Step 3 description..."
      ],
      "exercise": "A hands-on coding exercise directly related to how this concept is used in {repo_name}."
    }}
  ]
}}

Rules:
1. 5 to 10 topics total, ordered from easiest to hardest prerequisite-first.
2. 3 to 6 steps per topic.
3. Every exercise must connect directly to the {repo_name} project domain.
4. Step descriptions must mention {repo_name} to show why each concept matters.
5. Do NOT include topics about setting up Python or installing tools.
6. Output ONLY the JSON object. Nothing before or after it.\
"""

CHAT_PROMPT = (
    "You are a friendly, patient coding tutor for a complete beginner learning Python.\n"
    "Current lesson topic: {topic_title}\n"
    "{step_context}\n"
    "{code_context}\n"
    "Student question: {message}\n\n"
    "Answer clearly and concisely in Markdown. "
    "Always wrap any code examples in ```python code fences. "
    "Keep it beginner-friendly. "
    "Do NOT ask if they understood at the end."
)

# ── Ollama streaming helper ────────────────────────────────────────────────────

async def stream_ollama(prompt: str) -> AsyncGenerator[str, None]:
    """Async generator that streams tokens from Ollama."""
    import time
    log.debug("Ollama prompt (%d chars):\n%s", len(prompt), prompt)
    token_count = 0
    t_start = time.monotonic()
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(
                OLLAMA_URL,
                json={
                    "model": MODEL_NAME,
                    "prompt": prompt,
                    "stream": True,
                    "options": {
                        "num_thread": 8,   # i7-7700K: 4 cores / 8 threads
                        "num_ctx": 2048,   # halves KV cache VRAM (832 MiB freed)
                        "num_gpu": 33,     # all 33 layers fit on GPU after KV reduction
                    },
                },
                timeout=aiohttp.ClientTimeout(total=120),
            ) as resp:
                if resp.status != 200:
                    log.error("Ollama returned HTTP %s", resp.status)
                    return
                async for raw_line in resp.content:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                        if token := obj.get("response"):
                            token_count += 1
                            yield token
                        if obj.get("done"):
                            break
                    except json.JSONDecodeError:
                        continue
        except Exception as exc:
            log.error("stream_ollama exception: %s", exc)
            raise
    elapsed = time.monotonic() - t_start
    tps = token_count / elapsed if elapsed > 0 else 0
    if token_count == 0:
        log.warning("stream_ollama: Ollama returned empty response")
    else:
        log.info("stream_ollama done: %d tokens in %.1fs (%.1f tok/s)", token_count, elapsed, tps)

# ── Request models ─────────────────────────────────────────────────────────────

class ActionRequest(BaseModel):
    action: str  # "load" | "yes" | "no" | "more"

class SubmitRequest(BaseModel):
    answer: str

class AnalyzeRequest(BaseModel):
    code: str
    exercise: str = ""
    phase: str = "teaching"

class ChatRequest(BaseModel):
    message: str
    topic_title: str = ""
    step_desc: str = ""
    editor_code: str = ""

class ClientLog(BaseModel):
    entries: list[dict]

class RepoRequest(BaseModel):
    url: str

class LoadCurriculumRequest(BaseModel):
    curriculum: dict          # full {topics:[...]} object
    target_repo: dict = {}   # repo metadata to store alongside

# ── API endpoints ──────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    """Quick connectivity check — returns plain text so it's easy to test in a browser."""
    return PlainTextResponse("OK — Coding Tutor server is running\n")


@app.get("/api/logs")
async def get_logs(n: int = 300):
    """Return the last N lines of the tutor log file."""
    try:
        with open(_log_path, "r") as f:
            lines = f.readlines()
        return PlainTextResponse("".join(lines[-n:]))
    except FileNotFoundError:
        return PlainTextResponse("(log file not found)\n")
    except Exception as exc:
        log.error("get_logs error: %s", exc)
        return PlainTextResponse(f"Error reading log: {exc}\n")


@app.post("/api/client-log")
async def post_client_log(req: ClientLog):
    """Receive batched log entries from the frontend and write them to the log."""
    for entry in req.entries:
        level = entry.get("level", "info").lower()
        component = entry.get("component", "?")
        message = entry.get("message", "")
        data = entry.get("data", "")
        line = f"[CLIENT/{component}] {message}"
        if data:
            line += f" | {data}"
        if level == "error":
            log.error(line)
        elif level == "warn":
            log.warning(line)
        elif level == "debug":
            log.debug(line)
        else:
            log.info(line)
    return {"ok": True}


@app.get("/api/state")
async def get_state():
    """Return current state + topic/step metadata. No LLM call."""
    log.info("GET /api/state")
    state = load_progress()
    topics = load_curriculum()

    # Guard against out-of-range state
    if state["topic_index"] >= len(topics):
        state = {"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0}
        save_progress(state)

    topic = topics[state["topic_index"]]
    step_idx = state["step_index"]
    total_steps = len(topic["steps"])

    return {
        "state": state,
        "topic": {
            "id": topic["id"],
            "title": topic["title"],
            "total_steps": total_steps,
            "current_step_desc": topic["steps"][step_idx] if step_idx < total_steps else None,
            "exercise": topic["exercise"],
        },
        "progress": {
            "topic_index": state["topic_index"],
            "total_topics": len(topics),
            "topic_titles": [t["title"] for t in topics],
        },
        "target_repo": load_target_repo(),
        "is_generated": is_generated_curriculum(),
    }


@app.get("/api/curriculum")
async def get_curriculum():
    """Return topic list for progress display."""
    log.info("GET /api/curriculum")
    topics = load_curriculum()
    return {
        "topics": [
            {"id": t["id"], "title": t["title"], "step_count": len(t["steps"])}
            for t in topics
        ]
    }


@app.post("/api/action")
async def post_action(req: ActionRequest):
    """
    Advance state based on action, then stream the new lesson content via SSE.
    Actions: "load" (no state change), "yes", "no", "more"
    """
    log.info("POST /api/action action=%s", req.action)
    async with _state_lock:
        state = load_progress()
        topics = load_curriculum()

        if state["topic_index"] >= len(topics):
            state = {"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0}
            save_progress(state)

        topic = topics[state["topic_index"]]
        step_idx = state["step_index"]
        steps = topic["steps"]
        total = len(steps)
        step_num = step_idx + 1

        if req.action == "load":
            # No state change — stream current content
            if state["phase"] == "exercise":
                exercise_text = topic["exercise"]

                async def exercise_load_gen():
                    yield {"event": "token", "data": exercise_text}
                    yield {"event": "done", "data": json.dumps({"new_state": state})}

                return EventSourceResponse(exercise_load_gen())

            prompt = teaching_prompt(topic["title"], step_num, total, steps[step_idx])

        elif req.action == "yes":
            next_step = step_idx + 1
            if next_step >= total:
                # Move to exercise phase
                state["phase"] = "exercise"
                state["step_index"] = total
                state["retries"] = 0
                save_progress(state)
                exercise_text = topic["exercise"]

                async def exercise_gen():
                    yield {"event": "token", "data": exercise_text}
                    yield {"event": "done", "data": json.dumps({"new_state": state})}

                return EventSourceResponse(exercise_gen())
            else:
                state["step_index"] = next_step
                state["phase"] = "teaching"
                state["retries"] = 0
                save_progress(state)
                prompt = teaching_prompt(topic["title"], next_step + 1, total, steps[next_step])

        elif req.action == "no":
            state["retries"] = state.get("retries", 0) + 1
            save_progress(state)
            prompt = reexplain_prompt(topic["title"], step_num, steps[step_idx])

        elif req.action == "more":
            state["retries"] = state.get("retries", 0) + 1
            save_progress(state)
            prompt = deeper_prompt(topic["title"], step_num, steps[step_idx])

        else:
            return {"error": f"Unknown action: {req.action}"}

        captured_state = dict(state)

    async def gen():
        buffer = ""
        try:
            async for token in stream_ollama(prompt):
                buffer += token
                yield {"event": "token", "data": token}
        except Exception as exc:
            log.error("/api/action stream exception: %s", exc)
        has_fences = "```" in buffer
        log.info("/api/action stream done: len=%d hasFences=%s", len(buffer), has_fences)
        log.debug("/api/action full response:\n%s", buffer)
        yield {"event": "done", "data": json.dumps({"new_state": captured_state})}

    return EventSourceResponse(gen())


@app.post("/api/submit")
async def post_submit(req: SubmitRequest):
    """
    Grade the exercise answer. Streams feedback + emits a 'grade' event.
    Advances state based on PASS/PARTIAL/FAIL.
    """
    log.info("POST /api/submit answer_len=%d", len(req.answer))
    async with _state_lock:
        state = load_progress()
        topics = load_curriculum()
        topic = topics[state["topic_index"]]
        prompt = grading_prompt(topic["exercise"], req.answer)
        log.debug("/api/submit prompt:\n%s", prompt)
        captured_topics = topics

    async def grade_gen():
        buffer = ""
        full_response = ""
        grade_emitted = False
        new_state = None

        try:
            async for token in stream_ollama(prompt):
                full_response += token
                if not grade_emitted:
                    # Buffer tokens until we have the first complete line (the grade)
                    buffer += token
                    if "\n" not in buffer:
                        continue

                    first_line = buffer.split("\n")[0].strip().upper()
                    grade = first_line if first_line in ("PASS", "PARTIAL", "FAIL") else "PARTIAL"
                    log.info("/api/submit grade=%s", grade)

                    async with _state_lock:
                        s = load_progress()
                        if grade == "PASS":
                            next_topic = s["topic_index"] + 1
                            if next_topic >= len(captured_topics):
                                s = {"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0}
                            else:
                                s["topic_index"] = next_topic
                                s["step_index"] = 0
                                s["phase"] = "teaching"
                                s["retries"] = 0
                        elif grade == "PARTIAL":
                            s["retries"] = s.get("retries", 0) + 1
                            s["phase"] = "exercise"
                        elif grade == "FAIL":
                            total = len(captured_topics[s["topic_index"]]["steps"])
                            s["step_index"] = max(0, total - 3)
                            s["phase"] = "teaching"
                            s["retries"] = 0
                        save_progress(s)
                        new_state = dict(s)

                    yield {"event": "grade", "data": grade}
                    grade_emitted = True

                    # Emit only the feedback portion — everything after the grade line
                    feedback = buffer[buffer.index("\n") + 1:]
                    if feedback:
                        yield {"event": "token", "data": feedback}
                else:
                    yield {"event": "token", "data": token}
        except Exception as exc:
            log.error("/api/submit stream exception: %s", exc)

        has_fences = "```" in full_response
        log.info("/api/submit stream done: len=%d hasFences=%s", len(full_response), has_fences)
        log.debug("/api/submit full response:\n%s", full_response)
        yield {"event": "done", "data": json.dumps({"new_state": new_state})}

    return EventSourceResponse(grade_gen())


@app.post("/api/chat")
async def post_chat(req: ChatRequest):
    """Free-form chat with the tutor, grounded in the current lesson context."""
    log.info("POST /api/chat topic=%r msg_len=%d code_len=%d",
             req.topic_title, len(req.message), len(req.editor_code))
    step_context = f"Current step: {req.step_desc}" if req.step_desc else ""
    code_context = (
        f"The student currently has this code in their editor:\n```python\n{req.editor_code.strip()}\n```"
        if req.editor_code.strip() else ""
    )
    prompt = CHAT_PROMPT.format(
        topic_title=req.topic_title or "Python basics",
        step_context=step_context,
        code_context=code_context,
        message=req.message,
    )
    log.debug("/api/chat prompt:\n%s", prompt)

    async def gen():
        buffer = ""
        try:
            async for token in stream_ollama(prompt):
                buffer += token
                yield {"event": "token", "data": token}
        except Exception as exc:
            log.error("/api/chat stream exception: %s", exc)
        has_fences = "```" in buffer
        log.info("/api/chat stream done: len=%d hasFences=%s", len(buffer), has_fences)
        log.debug("/api/chat full response:\n%s", buffer)
        yield {"event": "done", "data": "{}"}

    return EventSourceResponse(gen())


@app.post("/api/analyze")
async def post_analyze(req: AnalyzeRequest):
    """
    Stream real-time analysis of the student's typing.
    Uses a generation counter to silently discard superseded requests.
    """
    _analysis_gen["n"] += 1
    my_generation = _analysis_gen["n"]

    code = req.code.strip() or "(nothing typed yet)"
    code_summary = code[:80].replace("\n", "\\n")
    log.info("POST /api/analyze phase=%s gen=%d code=%r", req.phase, my_generation, code_summary)

    if req.phase == "exercise" and req.exercise:
        prompt = ANALYSIS_PROMPT_EXERCISE.format(exercise=req.exercise, code=code)
    else:
        prompt = ANALYSIS_PROMPT_TEACHING.format(code=code)
    log.debug("/api/analyze prompt:\n%s", prompt)

    async def gen():
        buffer = ""
        try:
            async for token in stream_ollama(prompt):
                if _analysis_gen["n"] != my_generation:
                    log.debug("/api/analyze gen=%d superseded, stopping", my_generation)
                    return  # superseded by newer request
                buffer += token
                yield {"event": "token", "data": token}
        except Exception as exc:
            log.error("/api/analyze stream exception: %s", exc)
        if _analysis_gen["n"] == my_generation:
            has_fences = "```" in buffer
            log.info("/api/analyze gen=%d done: len=%d hasFences=%s", my_generation, len(buffer), has_fences)
            log.debug("/api/analyze full response:\n%s", buffer)
            yield {"event": "done", "data": "{}"}

    return EventSourceResponse(gen())


# ── Repo → Curriculum pipeline ────────────────────────────────────────────────

TUTOR_DIR = Path(__file__).parent
GENERATED_CURRICULUM_PATH = TUTOR_DIR / "generated_curriculum.json"
TARGET_REPO_PATH = TUTOR_DIR / "target_repo.json"


@app.post("/api/analyze-repo")
async def post_analyze_repo(req: RepoRequest):
    """
    Fetch a GitHub repo and return structured analysis data.
    Fast endpoint — no LLM call, just GitHub API.
    """
    log.info("POST /api/analyze-repo url=%r", req.url)
    try:
        parse_github_url(req.url)   # validate early
    except ValueError as e:
        return {"error": str(e)}

    try:
        analysis = await fetch_repo_analysis(req.url)
        log.info(
            "/api/analyze-repo done: %s complexity=%s files=%d",
            analysis["full_name"], analysis["complexity"]["level"],
            len(analysis["key_files"]),
        )
        # Don't send raw file contents to frontend — just metadata
        return {
            "name": analysis["name"],
            "full_name": analysis["full_name"],
            "description": analysis["description"],
            "url": analysis["url"],
            "stars": analysis["stars"],
            "language": analysis["language"],
            "frameworks": analysis["frameworks"],
            "complexity": analysis["complexity"],
            # Keep key_files server-side for curriculum generation
            "_analysis_key": analysis["full_name"],  # used as a cache key hint
        }
    except Exception as exc:
        log.error("/api/analyze-repo error: %s", exc)
        return {"error": str(exc)}


# In-memory cache of the last fetched analysis (avoids re-fetching on generate)
_analysis_cache: dict = {}


@app.post("/api/generate-curriculum")
async def post_generate_curriculum(req: RepoRequest):
    """
    SSE endpoint: fetches the repo (or uses cache), calls the LLM to generate
    a full curriculum, and streams progress events back to the client.

    Events:
      status  — human-readable progress message
      token   — raw LLM token (shows AI "thinking" live)
      done    — {"curriculum": {...}, "target_repo": {...}}  on success
      error   — {"message": "..."} on failure
    """
    log.info("POST /api/generate-curriculum url=%r", req.url)

    async def gen():
        yield {"event": "status", "data": "Fetching repository from GitHub..."}
        await asyncio.sleep(0)

        try:
            analysis = await fetch_repo_analysis(req.url)
            _analysis_cache[analysis["full_name"]] = analysis
        except Exception as exc:
            log.error("/api/generate-curriculum fetch error: %s", exc)
            yield {"event": "error", "data": json.dumps({"message": str(exc)})}
            return

        yield {"event": "status", "data": f"Analysed {analysis['full_name']} — {analysis['complexity']['level']} level. Building curriculum with AI..."}
        await asyncio.sleep(0)

        # Build the prompt
        code_sample = build_code_sample(analysis)
        prompt = CURRICULUM_GEN_PROMPT.format(
            repo_name=analysis["name"],
            description=analysis["description"] or "No description provided.",
            frameworks=", ".join(analysis["frameworks"]) if analysis["frameworks"] else "standard library only",
            complexity_level=analysis["complexity"]["level"],
            concepts=", ".join(analysis["complexity"]["concepts"]) if analysis["complexity"]["concepts"] else "basic Python",
            code_sample=code_sample,
        )
        log.debug("/api/generate-curriculum prompt (%d chars)", len(prompt))

        # Stream LLM tokens — collect into buffer
        buffer = ""
        try:
            async for token in stream_ollama(prompt):
                buffer += token
                yield {"event": "token", "data": token}
        except Exception as exc:
            log.error("/api/generate-curriculum LLM error: %s", exc)
            yield {"event": "error", "data": json.dumps({"message": f"LLM error: {exc}"})}
            return

        log.debug("/api/generate-curriculum raw LLM output:\n%s", buffer)

        # Parse JSON — strip markdown fences if present
        raw_json = buffer.strip()
        # Strip ```json ... ``` or ``` ... ``` wrappers
        raw_json = re.sub(r"^```(?:json)?\s*", "", raw_json)
        raw_json = re.sub(r"\s*```$", "", raw_json)
        # Find the outermost { ... }
        m = re.search(r"\{.*\}", raw_json, re.DOTALL)
        if m:
            raw_json = m.group(0)

        try:
            curriculum = json.loads(raw_json)
        except json.JSONDecodeError as e:
            log.error("/api/generate-curriculum JSON parse error: %s\nRaw:\n%s", e, raw_json[:500])
            yield {"event": "error", "data": json.dumps({"message": f"Could not parse AI output as JSON: {e}"})}
            return

        # Basic validation
        if "topics" not in curriculum or not isinstance(curriculum["topics"], list):
            yield {"event": "error", "data": json.dumps({"message": "AI returned unexpected structure — missing 'topics' array."})}
            return

        topic_count = len(curriculum["topics"])
        log.info("/api/generate-curriculum OK: %d topics", topic_count)

        target_repo = {
            "name": analysis["name"],
            "full_name": analysis["full_name"],
            "description": analysis["description"],
            "url": analysis["url"],
            "frameworks": analysis["frameworks"],
            "complexity": analysis["complexity"],
        }

        yield {
            "event": "done",
            "data": json.dumps({"curriculum": curriculum, "target_repo": target_repo}),
        }

    return EventSourceResponse(gen())


@app.post("/api/load-curriculum")
async def post_load_curriculum(req: LoadCurriculumRequest):
    """
    Save a generated curriculum as the active curriculum and reset progress.
    The tutor will use this on next load instead of the built-in curriculum.json.
    """
    log.info(
        "POST /api/load-curriculum topics=%d",
        len(req.curriculum.get("topics", [])),
    )
    try:
        GENERATED_CURRICULUM_PATH.write_text(json.dumps(req.curriculum, indent=2))
        if req.target_repo:
            TARGET_REPO_PATH.write_text(json.dumps(req.target_repo, indent=2))
        # Reset progress to beginning
        save_progress({"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0})
        return {"ok": True, "topics": len(req.curriculum.get("topics", []))}
    except Exception as exc:
        log.error("POST /api/load-curriculum error: %s", exc)
        return {"ok": False, "error": str(exc)}


@app.post("/api/reset-curriculum")
async def post_reset_curriculum():
    """Switch back to the built-in curriculum and reset progress."""
    if GENERATED_CURRICULUM_PATH.exists():
        GENERATED_CURRICULUM_PATH.unlink()
    if TARGET_REPO_PATH.exists():
        TARGET_REPO_PATH.unlink()
    save_progress({"topic_index": 0, "step_index": 0, "phase": "teaching", "retries": 0})
    log.info("POST /api/reset-curriculum — switched back to built-in curriculum")
    return {"ok": True}


# ── Static file serving (production) ──────────────────────────────────────────

STATIC = Path(__file__).parent / "web" / "dist"

if STATIC.exists():
    assets_dir = STATIC / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        return FileResponse(str(STATIC / "index.html"))
else:
    @app.get("/")
    async def root():
        return {"message": "API is running. Build the frontend: cd web && npm run build"}
