import subprocess
from pathlib import Path
try:
    from langchain_core.tools import tool
except ImportError:
    def tool(func):
        func.name = func.__name__
        return func

try:
    from config import REPO_ROOT
except ImportError:
    from .config import REPO_ROOT

BLOCKED_PREFIXES = (".git", ".env", "ai-org/.venv", "node_modules", "__pycache__")


def _resolve_safe_path(relative_path: str) -> Path:
    """Ensure all file operations stay strictly inside the Daily Close repo."""
    target = (REPO_ROOT / relative_path).resolve()
    if not str(target).startswith(str(REPO_ROOT)):
        raise ValueError(f"Security block: Path '{relative_path}' escapes repository root.")
    rel_str = str(target.relative_to(REPO_ROOT)).replace("\\", "/")
    if any(rel_str == p or rel_str.startswith(p + "/") for p in BLOCKED_PREFIXES):
        raise ValueError(f"Security block: Access to '{rel_str}' is restricted.")
    return target


@tool
def list_repo_files(sub_dir: str = "") -> str:
    """List files in the repository or a subdirectory (e.g., 'backend/app' or 'frontend/src')."""
    base = _resolve_safe_path(sub_dir) if sub_dir else REPO_ROOT
    if not base.exists():
        return f"Directory '{sub_dir}' does not exist."

    files = []
    for path in sorted(base.rglob("*")):
        if path.is_file():
            rel = str(path.relative_to(REPO_ROOT)).replace("\\", "/")
            if not any(part in BLOCKED_PREFIXES for part in path.parts):
                files.append(rel)
    return "\n".join(files[:300]) if files else "No files found."


@tool
def read_file(relative_path: str) -> str:
    """Read the contents of an existing file in the Daily Close repository."""
    target = _resolve_safe_path(relative_path)
    if not target.exists():
        return f"Error: File '{relative_path}' does not exist."
    return target.read_text(encoding="utf-8")


@tool
def write_file(relative_path: str, content: str) -> str:
    """Create or overwrite a file in the Daily Close repository."""
    target = _resolve_safe_path(relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Successfully wrote {relative_path} ({len(content)} chars)."


@tool
def run_verification_command(command: str, working_dir: str = "") -> str:
    """Run an allowed build, migration, or test command in backend or frontend."""
    allowed_prefixes = (
        "pytest",
        "alembic",
        "python -m pytest",
        "npm run build",
        "npx tsc",
        "git status",
        "git diff",
        "docker",
    )
    if not command.strip().startswith(allowed_prefixes):
        return f"Command blocked. Allowed commands must start with: {allowed_prefixes}"

    cwd = _resolve_safe_path(working_dir) if working_dir else REPO_ROOT
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = f"EXIT CODE: {result.returncode}\n"
        if result.stdout:
            output += f"STDOUT:\n{result.stdout[-4000:]}\n"
        if result.stderr:
            output += f"STDERR:\n{result.stderr[-4000:]}\n"
        return output
    except subprocess.TimeoutExpired:
        return "Error: Command timed out after 180 seconds."


ARCHITECT_TOOLS = [list_repo_files, read_file]
ENGINEER_TOOLS = [list_repo_files, read_file, write_file]
QA_TOOLS = [list_repo_files, read_file, run_verification_command]
