"""
Sandbox executor — runs code in an isolated Docker container.

How it works:
  1. All code files are written to a temp directory on the host.
  2. A fresh Docker container is started with that directory mounted read-only
     at /workspace and a writable /tmp for build artifacts.
  3. The container runs the entry command (e.g. `python main.py`,
     `bash run.sh`, `npm test`) then exits.
  4. stdout + stderr are captured and returned.
  5. Any files written to /workspace/output/ inside the container are
     copied back out as output artifacts.

Security:
  --network none         no outbound internet
  --read-only            immutable root filesystem
  --memory 256m          capped RAM
  --cpus 0.5             capped CPU
  --pids-limit 64        no fork bombs
  --no-new-privileges    no privilege escalation
  --cap-drop ALL         minimal capabilities

Requirements:
  The host running this code must have `docker` on PATH and the current
  process must be able to call it (socket mount in docker-compose).
"""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# language tag → (docker image, command to run {file})
_RUNTIMES: dict[str, tuple[str, str]] = {
    "python":     ("python:3.11-slim",  "python {file}"),
    "py":         ("python:3.11-slim",  "python {file}"),
    "javascript": ("node:20-slim",      "node {file}"),
    "js":         ("node:20-slim",      "node {file}"),
    "typescript": ("node:20-slim",      "npx --yes ts-node {file}"),
    "ts":         ("node:20-slim",      "npx --yes ts-node {file}"),
    "bash":       ("ubuntu:22.04",      "bash {file}"),
    "sh":         ("ubuntu:22.04",      "bash {file}"),
    "ruby":       ("ruby:3.2-slim",     "ruby {file}"),
    "rb":         ("ruby:3.2-slim",     "ruby {file}"),
    "go":         ("golang:1.21-alpine","go run {file}"),
    "rust":       ("rust:1.74-slim",    "rustc {file} -o /tmp/out && /tmp/out"),
}

# Well-known entry point filenames → language
_ENTRY_POINTS: list[tuple[str, str]] = [
    ("run.sh",        "bash"),
    ("test.sh",       "bash"),
    ("main.py",       "python"),
    ("app.py",        "python"),
    ("server.py",     "python"),
    ("manage.py",     "python"),
    ("index.js",      "javascript"),
    ("server.js",     "javascript"),
    ("app.js",        "javascript"),
    ("main.js",       "javascript"),
    ("index.ts",      "typescript"),
    ("main.ts",       "typescript"),
    ("main.go",       "go"),
    ("main.rb",       "ruby"),
    ("main.rs",       "rust"),
]

# Test runner commands per language (run when test files are found)
_TEST_RUNNERS: dict[str, str] = {
    "python":     "python -m pytest -v --tb=short 2>&1 || python -m unittest discover -v 2>&1",
    "javascript": "npm test 2>&1",
    "typescript": "npx jest 2>&1",
}


@dataclass
class SandboxResult:
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    timed_out: bool = False
    output_files: dict[str, bytes] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    @property
    def combined_output(self) -> str:
        parts = []
        if self.stdout:
            parts.append(self.stdout)
        if self.stderr:
            parts.append(f"STDERR:\n{self.stderr}")
        if self.timed_out:
            parts.append("⚠ Execution timed out.")
        return "\n".join(parts) or "(no output)"

    @property
    def error_summary(self) -> str:
        """Short error description for the agent to read."""
        if self.timed_out:
            return "Execution timed out."
        if self.exit_code != 0:
            # Last ~50 lines of stderr or stdout
            err = (self.stderr or self.stdout or "unknown error")
            lines = err.strip().splitlines()
            return "\n".join(lines[-50:])
        return ""


async def run_sandbox(
    files: dict[str, str],
    entry: str | None = None,
    language: str | None = None,
    timeout: int = 60,
    run_tests: bool = True,
) -> SandboxResult:
    """
    Execute code files in a sandboxed Docker container.

    Args:
        files:    {filename: content} — all files to write into /workspace
        entry:    which file to execute (auto-detected if omitted)
        language: runtime override (auto-detected from entry file if omitted)
        timeout:  max wall-clock seconds before the container is killed
        run_tests: if test files are found and entry is None, prefer running tests

    Returns:
        SandboxResult
    """
    if not files:
        return SandboxResult(stderr="No files to execute.", exit_code=1)

    # Auto-detect entry point
    if entry is None:
        entry, language = _detect_entry(files, run_tests)
    if language is None:
        language = _lang_from_filename(entry or "")

    if entry is None or language is None:
        return SandboxResult(
            stderr="Could not determine entry point or language from files: "
                   + ", ".join(files.keys()),
            exit_code=1,
        )

    runtime = _RUNTIMES.get(language.lower())
    if runtime is None:
        return SandboxResult(
            stderr=f"No Docker runtime configured for language '{language}'.",
            exit_code=1,
        )

    docker_image, cmd_template = runtime
    cmd = cmd_template.format(file=entry)

    # Write files to a temp directory
    tmpdir = tempfile.mkdtemp(prefix="agentos_sb_")
    output_dir = Path(tmpdir) / "output"
    output_dir.mkdir()

    try:
        for filename, content in files.items():
            dest = Path(tmpdir) / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                dest.write_bytes(content)
            else:
                dest.write_text(content, encoding="utf-8")

        docker_args = [
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "256m",
            "--cpus", "0.5",
            "--pids-limit", "64",
            "--no-new-privileges",
            "--cap-drop", "ALL",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,size=128m",
            "--tmpfs", "/root:rw,size=32m",
            "-v", f"{tmpdir}:/workspace:ro",
            "-v", f"{str(output_dir)}:/workspace/output:rw",
            "-w", "/workspace",
            docker_image,
            "sh", "-c", cmd,
        ]

        logger.info("Sandbox: %s  entry=%s  image=%s", list(files.keys()), entry, docker_image)

        proc = await asyncio.create_subprocess_exec(
            *docker_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        timed_out = False
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
                await proc.communicate()
            except Exception:
                pass
            timed_out = True
            stdout_b, stderr_b = b"", b""

        # Collect any files the code wrote to /workspace/output/
        output_files: dict[str, bytes] = {}
        for f in output_dir.rglob("*"):
            if f.is_file():
                rel = str(f.relative_to(output_dir))
                try:
                    output_files[rel] = f.read_bytes()
                except Exception:
                    pass

        return SandboxResult(
            stdout=stdout_b.decode("utf-8", errors="replace"),
            stderr=stderr_b.decode("utf-8", errors="replace"),
            exit_code=proc.returncode if not timed_out else -1,
            timed_out=timed_out,
            output_files=output_files,
        )

    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _detect_entry(files: dict[str, str], prefer_tests: bool) -> tuple[str | None, str | None]:
    """Auto-detect the best entry point + language from a set of files."""
    names = set(files.keys())

    # If agent wrote a run.sh or test.sh, always prefer that
    for ep in ("run.sh", "test.sh"):
        if ep in names:
            return ep, "bash"

    # Prefer test files if run_tests=True
    if prefer_tests:
        for name in sorted(names):
            if re.match(r"(test_.*\.py|.*_test\.py)$", name):
                return _make_test_runner(files, "python"), "bash"
            if re.match(r".*\.(test|spec)\.(js|ts)$", name):
                return _make_test_runner(files, "javascript"), "bash"

    # Well-known entry points in priority order
    for ep, lang in _ENTRY_POINTS:
        if ep in names:
            return ep, lang

    # Fall back to the first file that matches a known language
    for name in sorted(names):
        lang = _lang_from_filename(name)
        if lang:
            return name, lang

    return None, None


def _make_test_runner(files: dict[str, str], language: str) -> str:
    """
    Write a test.sh into files (in memory) and return 'test.sh'.
    The shell script installs deps (if needed) and runs tests.
    """
    if language == "python":
        script = "#!/bin/bash\nset -e\npip install -q pytest 2>/dev/null || true\npython -m pytest -v --tb=short\n"
    else:
        script = "#!/bin/bash\nset -e\nnpm install --silent 2>/dev/null || true\nnpm test\n"
    files["test.sh"] = script
    return "test.sh"


def _lang_from_filename(filename: str) -> str | None:
    ext_map = {
        ".py": "python", ".js": "javascript", ".ts": "typescript",
        ".sh": "bash", ".rb": "ruby", ".go": "go", ".rs": "rust",
    }
    return ext_map.get(Path(filename).suffix.lower())


def detect_if_runnable(files: dict[str, str]) -> bool:
    """Return True if we think we can execute something in these files."""
    if not files:
        return False
    # Has an explicit runner
    if "run.sh" in files or "test.sh" in files:
        return True
    # Has a well-known entry point
    for ep, _ in _ENTRY_POINTS:
        if ep in files:
            return True
    # Has any runnable source file
    runnable_exts = {".py", ".js", ".ts", ".sh", ".rb", ".go", ".rs"}
    return any(Path(f).suffix.lower() in runnable_exts for f in files)
