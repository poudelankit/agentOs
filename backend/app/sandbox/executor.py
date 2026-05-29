"""
Sandbox executor — runs agent-generated code in an isolated Docker container.

Architecture
────────────
The worker (agentos-worker-runs) runs inside Docker. To spawn a child container
it shares the host Docker socket (/var/run/docker.sock). The critical constraint:

    Any path passed to `docker run -v <host_path>:<container_path>` must exist
    on the HOST, not inside the worker container.

We solve this by writing all sandbox files into /tmp/agentos-storage/sandbox/,
which is bind-mounted from the host in docker-compose.yml:
    volumes:
        - /tmp/agentos-storage:/tmp/agentos-storage

So /tmp/agentos-storage/sandbox/sb_xxx/ is the same path on host and worker.
Docker daemon can mount it into the sandbox container correctly.

Network
───────
Network access is ALLOWED so agents can run `pip install` / `npm install`.
The sandbox container gets a unique name so timeouts can kill it by name.

Languages
─────────
Each language maps to a Docker image + shell command.
Alpine variants are used where possible to keep images small.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Base directory for sandbox workspaces — must match the host bind-mount path
SANDBOX_BASE = Path("/tmp/agentos-storage/sandbox")

def _ensure_sandbox_base() -> None:
    """Create the sandbox base dir with world-write permissions if it doesn't exist."""
    try:
        SANDBOX_BASE.mkdir(parents=True, exist_ok=True)
        SANDBOX_BASE.chmod(0o777)
    except PermissionError:
        # Running as non-root inside Docker — the dir should already exist
        # (created by docker-compose or a previous root run)
        pass

_ensure_sandbox_base()

# Language → (docker image, shell command; {file} is replaced with entry point)
RUNTIMES: dict[str, tuple[str, str]] = {
    "python":     ("python:3.11-alpine",  "pip install -r requirements.txt -q 2>/dev/null || true && python {file}"),
    "py":         ("python:3.11-alpine",  "pip install -r requirements.txt -q 2>/dev/null || true && python {file}"),
    "javascript": ("node:20-alpine",      "npm install --silent 2>/dev/null || true && node {file}"),
    "js":         ("node:20-alpine",      "npm install --silent 2>/dev/null || true && node {file}"),
    "typescript": ("node:20-alpine",      "npm install --silent 2>/dev/null || true && npx ts-node {file}"),
    "ts":         ("node:20-alpine",      "npm install --silent 2>/dev/null || true && npx ts-node {file}"),
    "bash":       ("alpine:3.19",         "sh {file}"),
    "sh":         ("alpine:3.19",         "sh {file}"),
    "ruby":       ("ruby:3.2-alpine",     "bundle install -q 2>/dev/null || true && ruby {file}"),
    "go":         ("golang:1.21-alpine",  "go run {file}"),
}

# Well-known entry points checked in priority order
ENTRY_POINTS: list[tuple[str, str]] = [
    ("run.sh",     "bash"),
    ("test.sh",    "bash"),
    ("main.py",    "python"),
    ("app.py",     "python"),
    ("server.py",  "python"),
    ("index.js",   "javascript"),
    ("app.js",     "javascript"),
    ("server.js",  "javascript"),
    ("index.ts",   "typescript"),
    ("main.go",    "go"),
    ("main.rb",    "ruby"),
]

EXT_TO_LANG: dict[str, str] = {
    ".py": "python", ".js": "javascript", ".ts": "typescript",
    ".sh": "bash", ".rb": "ruby", ".go": "go",
}


@dataclass
class SandboxResult:
    stdout:       str   = ""
    stderr:       str   = ""
    exit_code:    int   = 0
    timed_out:    bool  = False
    output_files: dict[str, bytes] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    @property
    def combined_output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout)
        if self.stderr.strip():
            parts.append(f"STDERR:\n{self.stderr}")
        if self.timed_out:
            parts.append("⏱ Execution timed out.")
        return "\n".join(parts) if parts else "(no output)"

    @property
    def error_summary(self) -> str:
        """Last 50 lines of error output — fed back to the agent for debugging."""
        if self.timed_out:
            return "Execution timed out."
        raw = (self.stderr or self.stdout or "unknown error").strip()
        lines = raw.splitlines()
        return "\n".join(lines[-50:])


async def run_sandbox(
    files: dict[str, str],
    entry: str | None = None,
    language: str | None = None,
    timeout: int = 120,
) -> SandboxResult:
    """
    Execute code files in a Docker container.

    Args:
        files:    {filename → content}  written to /workspace inside the container
        entry:    file to run (auto-detected from ENTRY_POINTS if omitted)
        language: runtime key (auto-detected from entry file extension if omitted)
        timeout:  max seconds before the container is killed

    Returns:
        SandboxResult with stdout, stderr, exit_code, and any output_files
    """
    if not files:
        return SandboxResult(stderr="No files provided.", exit_code=1)

    # Detect entry point and language
    if entry is None:
        entry, language = _detect_entry(files)
    if language is None and entry:
        language = EXT_TO_LANG.get(Path(entry).suffix.lower())
    if not entry or not language:
        return SandboxResult(
            stderr=f"Cannot determine entry point from files: {list(files.keys())}",
            exit_code=1,
        )

    runtime = RUNTIMES.get(language.lower())
    if not runtime:
        return SandboxResult(
            stderr=f"No Docker runtime for language '{language}'.",
            exit_code=1,
        )

    docker_image, cmd_template = runtime
    cmd = cmd_template.format(file=entry)

    # Create workspace under the shared bind-mount path
    sandbox_id    = uuid.uuid4().hex[:12]
    workspace     = SANDBOX_BASE / sandbox_id
    output_dir    = workspace / "output"
    workspace.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Write all agent files into the workspace
        for filename, content in files.items():
            dest = workspace / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

        container_name = f"agentos-sb-{sandbox_id}"

        docker_args = [
            "docker", "run", "--rm",
            "--name", container_name,
            "--memory", "512m",
            "--cpus", "1.0",
            "-v", f"{workspace}:/workspace",   # host path → container /workspace
            "-v", f"{output_dir}:/output",     # writable output dir
            "-w", "/workspace",
            docker_image,
            "sh", "-c", cmd,
        ]

        logger.info(
            "Sandbox %s: image=%s entry=%s files=%s",
            sandbox_id, docker_image, entry, list(files.keys())
        )

        proc = await asyncio.create_subprocess_exec(
            *docker_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        timed_out = False
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            timed_out = True
            stdout_b, stderr_b = b"", b""
            # Kill the named container so it doesn't linger
            try:
                kill = await asyncio.create_subprocess_exec(
                    "docker", "stop", container_name,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await asyncio.wait_for(kill.wait(), timeout=10)
            except Exception:
                pass

        # Collect any files the code wrote to /output inside the container
        # (maps to output_dir on host)
        output_files: dict[str, bytes] = {}
        for f in output_dir.rglob("*"):
            if f.is_file():
                try:
                    output_files[str(f.relative_to(output_dir))] = f.read_bytes()
                except Exception:
                    pass

        exit_code = proc.returncode if not timed_out else -1
        result = SandboxResult(
            stdout=stdout_b.decode("utf-8", errors="replace"),
            stderr=stderr_b.decode("utf-8", errors="replace"),
            exit_code=exit_code,
            timed_out=timed_out,
            output_files=output_files,
        )

        logger.info(
            "Sandbox %s finished: exit=%s timed_out=%s stdout_len=%d stderr_len=%d",
            sandbox_id, exit_code, timed_out,
            len(result.stdout), len(result.stderr),
        )
        return result

    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def detect_if_runnable(files: dict[str, str]) -> bool:
    """Return True if we can find an entry point in these files."""
    if not files:
        return False
    names = set(files.keys())
    for ep, _ in ENTRY_POINTS:
        if ep in names:
            return True
    return any(Path(f).suffix.lower() in EXT_TO_LANG for f in names)


# ── Private helpers ───────────────────────────────────────────────────────────

def _detect_entry(files: dict[str, str]) -> tuple[str | None, str | None]:
    """Return (entry_filename, language) from a set of files."""
    names = set(files.keys())
    for ep, lang in ENTRY_POINTS:
        if ep in names:
            return ep, lang
    # Fall back to first file with a known extension
    for name in sorted(names):
        lang = EXT_TO_LANG.get(Path(name).suffix.lower())
        if lang:
            return name, lang
    return None, None
