"""
repo_analyzer.py
Fetches a GitHub repo, selects key files, scores complexity,
and prepares structured data for curriculum generation.
"""

import re
import base64
import aiohttp
from pathlib import Path


GITHUB_API = "https://api.github.com"

# Files we always want if they exist
PRIORITY_NAMES = [
    "README.md", "README.rst", "README.txt",
    "requirements.txt", "setup.py", "pyproject.toml", "Pipfile",
    "main.py", "app.py", "__main__.py", "run.py", "cli.py",
    "index.py", "server.py", "bot.py", "game.py", "scraper.py",
]

# Patterns that indicate harder concepts and their weight
COMPLEXITY_PATTERNS = [
    (r"\basync def\b",          "async/await",          2),
    (r"\bawait\b",              "async/await",          0),  # don't double count
    (r"\bclass\b",              "classes (OOP)",        1),
    (r"@\w+",                   "decorators",           1),
    (r"\byield\b",              "generators",           2),
    (r"\blambda\b",             "lambda functions",     1),
    (r"\bthreading\b",          "threading",            2),
    (r"\bmultiprocessing\b",    "multiprocessing",      2),
    (r"\bsubprocess\b",         "subprocess",           1),
    (r"\bsocket\b",             "sockets/networking",   2),
    (r"__\w+__",                "dunder methods",       1),
    (r"\bwith\b",               "context managers",     1),
    (r"\btry\b",                "exception handling",   1),
    (r"\bimport\b",             "modules/imports",      0),
    (r"\bopen\(",               "file I/O",             1),
]


def _get_github_token() -> str:
    """Read stored GitHub token from git credentials."""
    cred_path = Path.home() / ".git-credentials"
    if cred_path.exists():
        m = re.search(r"https://[^:]+:([^@]+)@github\.com", cred_path.read_text())
        if m:
            return m.group(1)
    return ""


def parse_github_url(url: str) -> tuple[str, str]:
    """
    Extract (owner, repo) from any GitHub URL format.
    Accepts: https://github.com/owner/repo, github.com/owner/repo, owner/repo
    """
    url = url.strip().rstrip("/")
    url = re.sub(r"^https?://", "", url)
    url = re.sub(r"^github\.com/", "", url)
    # Strip .git suffix
    url = re.sub(r"\.git$", "", url)
    parts = url.split("/")
    if len(parts) < 2:
        raise ValueError(f"Cannot parse GitHub URL: {url!r}")
    return parts[0], parts[1]


def _select_key_files(tree_items: list[dict]) -> list[str]:
    """
    Choose the most informative files from a repo tree.
    Returns up to 8 file paths, prioritizing entry points and config.
    """
    blobs = {
        item["path"]
        for item in tree_items
        if item.get("type") == "blob"
    }

    chosen = []

    # 1. Named priority files (in order)
    for name in PRIORITY_NAMES:
        if name in blobs and name not in chosen:
            chosen.append(name)

    # 2. Any .py in the root not already chosen
    for path in sorted(blobs):
        if "/" not in path and path.endswith(".py") and path not in chosen:
            chosen.append(path)

    # 3. src/ and lib/ python files
    for path in sorted(blobs):
        if (path.startswith(("src/", "lib/"))
                and path.endswith(".py")
                and "test" not in path.lower()
                and path not in chosen):
            chosen.append(path)

    # 4. Any other .py not in test directories
    for path in sorted(blobs):
        if (path.endswith(".py")
                and "test" not in path.lower()
                and path not in chosen):
            chosen.append(path)

    return chosen[:8]


def _score_complexity(all_code: str) -> dict:
    """
    Scan combined source code for hard concepts.
    Returns level (Beginner/Intermediate/Advanced), numeric score, detected concepts.
    """
    score = 0
    seen_concepts = set()

    for pattern, concept, weight in COMPLEXITY_PATTERNS:
        if concept in seen_concepts:
            continue
        if re.search(pattern, all_code):
            score += weight
            if concept:
                seen_concepts.add(concept)

    lines = all_code.count("\n")
    if lines > 600:
        score += 2
    elif lines > 250:
        score += 1

    if score <= 2:
        level = "Beginner"
    elif score <= 5:
        level = "Intermediate"
    else:
        level = "Advanced"

    return {
        "score": score,
        "level": level,
        "concepts": sorted(seen_concepts),
        "total_lines": lines,
    }


async def _fetch_json(session: aiohttp.ClientSession, url: str) -> dict:
    async with session.get(url) as resp:
        resp.raise_for_status()
        return await resp.json()


async def _fetch_file_content(
    session: aiohttp.ClientSession, owner: str, repo: str, path: str
) -> str | None:
    """Fetch a single file's content via GitHub API. Returns decoded text or None."""
    url = f"{GITHUB_API}/repos/{owner}/{repo}/contents/{path}"
    try:
        data = await _fetch_json(session, url)
        if data.get("encoding") == "base64" and data.get("content"):
            raw = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
            # Trim very long files to first 200 lines
            lines = raw.splitlines()
            if len(lines) > 200:
                raw = "\n".join(lines[:200]) + f"\n... [{len(lines)-200} more lines]"
            return raw
    except Exception:
        pass
    return None


async def fetch_repo_analysis(url: str) -> dict:
    """
    Main entry point. Given a GitHub URL, returns a structured analysis dict:
    {
        owner, repo, name, description, stars,
        default_branch, language, topics,
        key_files: {path: content},
        complexity: {level, score, concepts, total_lines},
        frameworks: [...],
    }
    Raises ValueError for bad URLs, aiohttp errors for network issues.
    """
    owner, repo = parse_github_url(url)
    token = _get_github_token()

    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "python-coding-tutor",
    }
    if token:
        headers["Authorization"] = f"token {token}"

    async with aiohttp.ClientSession(headers=headers) as session:
        # 1. Repo metadata
        meta = await _fetch_json(session, f"{GITHUB_API}/repos/{owner}/{repo}")

        # 2. File tree (recursive)
        branch = meta.get("default_branch", "main")
        try:
            tree_data = await _fetch_json(
                session,
                f"{GITHUB_API}/repos/{owner}/{repo}/git/trees/{branch}?recursive=1",
            )
            tree_items = tree_data.get("tree", [])
        except Exception:
            tree_items = []

        # 3. Select + fetch key files
        key_paths = _select_key_files(tree_items)
        key_files: dict[str, str] = {}
        for path in key_paths:
            content = await _fetch_file_content(session, owner, repo, path)
            if content:
                key_files[path] = content

    # 4. Complexity
    all_code = "\n".join(key_files.values())
    complexity = _score_complexity(all_code)

    # 5. Framework detection from requirements / imports
    frameworks = _detect_frameworks(all_code, key_files)

    return {
        "owner": owner,
        "repo": repo,
        "name": meta.get("name", repo),
        "full_name": meta.get("full_name", f"{owner}/{repo}"),
        "description": meta.get("description") or "",
        "stars": meta.get("stargazers_count", 0),
        "language": meta.get("language") or "Python",
        "topics": meta.get("topics", []),
        "url": f"https://github.com/{owner}/{repo}",
        "key_files": key_files,
        "complexity": complexity,
        "frameworks": frameworks,
    }


def _detect_frameworks(all_code: str, key_files: dict) -> list[str]:
    """Detect common Python frameworks from imports and requirements."""
    found = []
    checks = {
        "Flask":          r"\bflask\b",
        "FastAPI":        r"\bfastapi\b",
        "Django":         r"\bdjango\b",
        "Requests":       r"\brequests\b",
        "BeautifulSoup":  r"\bbeautifulsoup4|bs4\b",
        "Pygame":         r"\bpygame\b",
        "Pandas":         r"\bpandas\b",
        "NumPy":          r"\bnumpy\b",
        "SQLite":         r"\bsqlite3\b",
        "SQLAlchemy":     r"\bsqlalchemy\b",
        "Click":          r"\bclick\b",
        "Typer":          r"\btyper\b",
        "Discord.py":     r"\bdiscord\b",
        "Telegram":       r"\btelegram\b",
        "OpenAI":         r"\bopenai\b",
        "Anthropic":      r"\banthropics?\b",
        "aiohttp":        r"\baiohttp\b",
        "httpx":          r"\bhttpx\b",
        "Pydantic":       r"\bpydantic\b",
        "pytest":         r"\bpytest\b",
    }
    code_lower = all_code.lower()
    for name, pattern in checks.items():
        if re.search(pattern, code_lower):
            found.append(name)
    return found


def build_code_sample(analysis: dict, max_chars: int = 4000) -> str:
    """
    Build a condensed code sample string for the LLM curriculum prompt.
    Prioritizes non-README files and trims to max_chars total.
    """
    parts = []
    total = 0

    # Put README last so actual code comes first
    readme_keys = [k for k in analysis["key_files"] if "readme" in k.lower()]
    code_keys = [k for k in analysis["key_files"] if "readme" not in k.lower()]

    for path in code_keys + readme_keys:
        content = analysis["key_files"][path]
        snippet = f"### {path}\n{content}\n"
        if total + len(snippet) > max_chars:
            remaining = max_chars - total
            if remaining > 200:
                snippet = f"### {path}\n{content[:remaining]}...\n"
                parts.append(snippet)
            break
        parts.append(snippet)
        total += len(snippet)

    return "\n".join(parts)
