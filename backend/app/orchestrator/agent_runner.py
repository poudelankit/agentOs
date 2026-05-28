"""
Agent Runner — executes tasks using a model provider.

For coding tasks the runner drives a write → run → debug → fix loop:
  1. Agent writes code (code blocks extracted as files).
  2. Code is executed in a sandboxed Docker container.
  3. If exit_code != 0 the agent sees the error output and rewrites.
  4. Loop repeats up to MAX_DEBUG_ATTEMPTS.
  5. Final working files are saved as RunArtifacts.

For image tasks the provider's image API is called directly (e.g. DALL-E 3).

For everything else (analysis, planning, synthesis) the provider's chat API
is called once and the response is stored.  No file is saved for plain prose.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from sqlalchemy import select

from app.providers.base import ProviderRequest
from app.providers.gateway import provider_gateway

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.agent import Agent
    from app.models.task import Task

EventCallback = Callable[[str, dict], Awaitable[None]]
logger = logging.getLogger(__name__)

MAX_DEBUG_ATTEMPTS = 5   # write → run → fix cycles

_LANG_EXT: dict[str, str] = {
    "python": ".py", "py": ".py",
    "javascript": ".js", "js": ".js",
    "typescript": ".ts", "ts": ".ts",
    "tsx": ".tsx", "jsx": ".jsx",
    "html": ".html", "css": ".css", "scss": ".scss",
    "json": ".json", "yaml": ".yaml", "yml": ".yml", "toml": ".toml",
    "bash": ".sh", "sh": ".sh", "shell": ".sh",
    "sql": ".sql", "rust": ".rs", "go": ".go",
    "java": ".java", "c": ".c", "cpp": ".cpp", "c++": ".cpp",
    "csharp": ".cs", "cs": ".cs", "php": ".php",
    "ruby": ".rb", "rb": ".rb", "swift": ".swift", "kotlin": ".kt",
    "r": ".r", "markdown": ".md", "md": ".md",
    "xml": ".xml", "csv": ".csv", "txt": ".txt",
    "dockerfile": "Dockerfile", "makefile": "Makefile",
}

# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are {agent_name}.

Role: {role}
Authority level: {authority_level}

Project goal:
{project_goal}

Decisions to follow:
{official_decisions}

Current task:
{task_objective}

Constraints:
{constraints}

Acceptance criteria:
{acceptance_criteria}

{prev_work_section}
━━━ HOW TO FORMAT YOUR OUTPUT ━━━

FOR CODE / SCRIPTS / APPS
  Write every file in a fenced code block tagged with the FILENAME:

    ```main.py
    def main():
        print("Hello")
    ```

    ```requirements.txt
    flask==3.0.0
    ```

  ALWAYS write a run.sh that installs dependencies and runs/tests the code:

    ```run.sh
    #!/bin/bash
    set -e
    pip install -r requirements.txt
    python main.py
    ```

  Rules:
  - COMPLETE file contents — no placeholders, no TODO, no truncation
  - Include ALL files (source, config, tests, requirements, run.sh)
  - run.sh should both install deps AND run the code / tests
  - Use `set -e` in run.sh so any error causes failure

FOR DOCUMENTS / REPORTS / ANALYSIS
  Write as plain prose. Do NOT wrap in a code block.

FOR DATA FILES (CSV, JSON, YAML)
  Tag with filename: ```data.csv

IMPORTANT: Write production-quality, complete, working code.
"""

CODE_EXTENSIONS = {".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".rb",
                   ".java", ".c", ".cpp", ".cs", ".php", ".sh", ".bash"}


class AgentRunner:

    # ── Primary: text / code task ────────────────────────────────────────────

    async def execute_task(
        self,
        *,
        task: "Task",
        agent: "Agent",
        db: "AsyncSession",
        official_decisions: list[str] | None = None,
        project_goal: str = "",
        run_id: uuid.UUID | None = None,
        on_event: EventCallback | None = None,
    ) -> dict[str, Any]:
        """
        Execute a task.  If the agent produces runnable code, drive the
        write → sandbox → debug loop.  Otherwise store the raw response.
        """
        from app.models.agent_output import AgentOutput
        from app.sandbox.executor import run_sandbox, detect_if_runnable

        model    = await self._resolve_model(agent, db)
        provider = await self._resolve_provider(model, db)

        system_prompt = self._build_system_prompt(
            agent, task, project_goal, official_decisions or []
        )
        user_message = f"Complete this task:\n\n{task.objective}\n\nProduce your full output now."

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_message},
        ]

        prompt_hash  = hashlib.sha256(system_prompt.encode()).hexdigest()
        context_hash = hashlib.sha256(user_message.encode()).hexdigest()

        logger.info("Task %s — agent %s — %s/%s", task.id, agent.name,
                    provider.provider_type, model.model_name)

        if on_event:
            await on_event("agent.prompt_sent", {
                "task_id": str(task.id),
                "task_title": task.title,
                "agent_name": agent.name,
                "model": model.model_name,
                "provider_type": provider.provider_type,
                "user_message_preview": user_message[:400],
                "message": f"{agent.name} → {model.model_name}: '{task.title}'",
            })

        eff_run_id = run_id or task.run_id
        last_raw   = ""
        files_written: list[str] = []
        sandbox_output = ""

        # ── Write → run → debug loop ────────────────────────────────────────
        for attempt in range(MAX_DEBUG_ATTEMPTS):
            response = await provider_gateway.call(
                provider=provider,
                request=ProviderRequest(
                    model=model.model_name,
                    messages=messages,
                    temperature=0.2,
                    metadata={"task_id": str(task.id), "agent_id": str(agent.id)},
                ),
                db=db,
                project_id=task.project_id,
                run_id=eff_run_id,
                task_id=task.id,
                agent_id=agent.id,
            )

            last_raw = response.content or ""
            code_files = _extract_code_blocks(last_raw)

            # No runnable code — just store the text and stop
            if not detect_if_runnable(code_files):
                if on_event:
                    await on_event("agent.response_received", {
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "agent_name": agent.name,
                        "model": response.model,
                        "summary": last_raw[:600],
                        "message": f"{agent.name} completed '{task.title}' (text output)",
                    })
                break

            # ── Run in sandbox ──────────────────────────────────────────────
            if on_event:
                await on_event("sandbox.running", {
                    "task_id": str(task.id),
                    "task_title": task.title,
                    "agent_name": agent.name,
                    "attempt": attempt + 1,
                    "files": list(code_files.keys()),
                    "message": f"Running code in sandbox (attempt {attempt + 1})…",
                })

            result = await run_sandbox(code_files, timeout=60)
            sandbox_output = result.combined_output

            if on_event:
                await on_event(
                    "sandbox.success" if result.success else "sandbox.error",
                    {
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "agent_name": agent.name,
                        "attempt": attempt + 1,
                        "exit_code": result.exit_code,
                        "output_preview": sandbox_output[:600],
                        "message": (
                            f"Sandbox {'✓ passed' if result.success else '✗ failed'} "
                            f"(attempt {attempt + 1})"
                            + (f": {result.error_summary[:200]}" if not result.success else "")
                        ),
                    },
                )

            if result.success:
                # Save any files written to /workspace/output/ inside sandbox
                if result.output_files:
                    extra = await self._save_binary_artifacts(
                        result.output_files, eff_run_id, task.id, agent.id, db
                    )
                    files_written.extend(extra)
                break  # done — save the code files below

            # Failed — ask agent to fix, then loop
            if attempt < MAX_DEBUG_ATTEMPTS - 1:
                messages.append({"role": "assistant", "content": last_raw})
                messages.append({
                    "role": "user",
                    "content": (
                        f"Running your code produced this error "
                        f"(exit code {result.exit_code}):\n\n"
                        f"```\n{result.error_summary[:3000]}\n```\n\n"
                        "Fix the code and rewrite ALL files completely. "
                        "Make sure run.sh actually fixes and re-runs everything."
                    ),
                })
                if on_event:
                    await on_event("sandbox.debug", {
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "agent_name": agent.name,
                        "attempt": attempt + 1,
                        "error_preview": result.error_summary[:300],
                        "message": f"{agent.name} is debugging (attempt {attempt + 1}/{MAX_DEBUG_ATTEMPTS})…",
                    })
            else:
                logger.warning("Task %s: sandbox still failing after %d attempts", task.id, MAX_DEBUG_ATTEMPTS)

        # ── Save final code files as artifacts ──────────────────────────────
        code_files = _extract_code_blocks(last_raw)
        if code_files:
            saved = await self._save_file_artifacts(
                code_files, eff_run_id, task.id, agent.id, db
            )
            files_written.extend(saved)

        output = {
            "summary": last_raw[:2000],
            "raw_content": last_raw,
            "files_written": list(dict.fromkeys(files_written)),  # dedup, preserve order
            "sandbox_output": sandbox_output[:2000] if sandbox_output else None,
        }

        if on_event:
            await on_event("agent.response_received", {
                "task_id": str(task.id),
                "task_title": task.title,
                "agent_name": agent.name,
                "model": response.model,
                "summary": last_raw[:400],
                "files_written": files_written,
                "sandbox_passed": bool(sandbox_output and "error" not in sandbox_output.lower()[:50]),
                "token_input":  response.usage.input_tokens  if response.usage else 0,
                "token_output": response.usage.output_tokens if response.usage else 0,
                "message": f"{agent.name} completed '{task.title}'"
                           + (f" — {len(files_written)} file(s)" if files_written else ""),
            })

        ao = AgentOutput(
            project_id=task.project_id,
            run_id=eff_run_id,
            task_id=task.id,
            agent_id=agent.id,
            output=output,
            confidence=None,
            status="draft",
            deviation_flags=[],
            agent_version=agent.version,
            agent_prompt_version_id=agent.current_prompt_version_id,
            model_provider_id=provider.id,
            model_id_used=agent.model_id,
            model_name_used=response.model,
            system_prompt_hash=prompt_hash,
            context_pack_hash=context_hash,
        )
        db.add(ao)
        await db.flush()

        return {
            "output_id": str(ao.id),
            "output": output,
            "response": response,
            "files_written": files_written,
        }

    # ── Image generation task ────────────────────────────────────────────────

    async def execute_image_task(
        self,
        *,
        task: "Task",
        agent: "Agent",
        db: "AsyncSession",
        run_id: uuid.UUID | None = None,
        on_event: EventCallback | None = None,
    ) -> dict[str, Any]:
        """
        Call the provider's image API.  Saves the result as a RunArtifact.
        The task objective is used as the image prompt.
        """
        from app.models.agent_output import AgentOutput
        from app.models.run_artifact import RunArtifact
        from app.providers.base import ImageGenerationRequest
        from app.providers.registry import provider_registry
        from app.config import settings

        model    = await self._resolve_model(agent, db)
        provider = await self._resolve_provider(model, db)
        adapter  = provider_registry.get_adapter(provider)

        image_prompt = task.objective
        image_model  = _best_image_model(provider.provider_type)
        eff_run_id   = run_id or task.run_id

        if on_event:
            await on_event("agent.prompt_sent", {
                "task_id": str(task.id),
                "task_title": task.title,
                "agent_name": agent.name,
                "model": image_model,
                "provider_type": provider.provider_type,
                "user_message_preview": image_prompt[:400],
                "message": f"{agent.name} → {provider.provider_type} image API",
            })

        img = await adapter.generate_image(ImageGenerationRequest(
            prompt=image_prompt, model=image_model,
            size="1024x1024", quality="standard",
        ))

        if img.status != "completed" or not img.image_bytes:
            raise ValueError(f"Image generation failed: {img.error_message or 'no image returned'}")

        ext      = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(img.content_type, ".png")
        safetitle = re.sub(r"[^\w\-]", "_", task.title[:40]).strip("_") or "image"
        filename  = f"{safetitle}{ext}"

        storage_base = Path(settings.STORAGE_LOCAL_PATH) / "run_artifacts" / str(eff_run_id)
        storage_base.mkdir(parents=True, exist_ok=True)
        (storage_base / filename).write_bytes(img.image_bytes)

        db.add(RunArtifact(
            run_id=eff_run_id, task_id=task.id, agent_id=agent.id,
            filename=filename,
            storage_path=f"run_artifacts/{eff_run_id}/{filename}",
            content_type=img.content_type,
            size_bytes=len(img.image_bytes),
            description=image_prompt[:200],
        ))

        summary = f"Image generated: {filename}" + (
            f"\nRevised prompt: {img.revised_prompt}" if img.revised_prompt else ""
        )
        output = {"summary": summary, "files_written": [filename]}

        ao = AgentOutput(
            project_id=task.project_id, run_id=eff_run_id,
            task_id=task.id, agent_id=agent.id,
            output=output, status="draft", deviation_flags=[],
            agent_version=agent.version,
            agent_prompt_version_id=agent.current_prompt_version_id,
            model_provider_id=provider.id,
            model_id_used=agent.model_id, model_name_used=image_model,
            system_prompt_hash="", context_pack_hash="",
        )
        db.add(ao)
        await db.flush()

        if on_event:
            await on_event("agent.response_received", {
                "task_id": str(task.id), "task_title": task.title,
                "agent_name": agent.name, "model": image_model,
                "summary": summary, "files_written": [filename],
                "message": f"Image saved → {filename}",
            })

        return {"output_id": str(ao.id), "output": output, "response": None, "files_written": [filename]}

    # ── Internal helpers ─────────────────────────────────────────────────────

    async def _resolve_model(self, agent, db):
        from app.models.model import Model
        r = await db.execute(select(Model).where(Model.id == agent.model_id))
        m = r.scalar_one_or_none()
        if not m:
            raise ValueError(f"Model not found for agent {agent.id}")
        return m

    async def _resolve_provider(self, model, db):
        from app.models.model_provider import ModelProvider
        r = await db.execute(select(ModelProvider).where(ModelProvider.id == model.provider_id))
        p = r.scalar_one_or_none()
        if not p:
            raise ValueError(f"Provider not found for model {model.id}")
        return p

    def _build_system_prompt(self, agent, task, project_goal: str, decisions: list[str]) -> str:
        prev_outputs = (task.input_context or {}).get("previous_task_outputs", [])
        prev_section = ""
        if prev_outputs:
            lines = ["━━━ PRIOR WORK (build on this, do not repeat) ━━━\n"]
            for i, p in enumerate(prev_outputs, 1):
                lines.append(f"Agent {i} — {p.get('title', '')}:")
                lines.append(p.get("summary", "")[:600])
                if p.get("files_written"):
                    lines.append(f"Files: {', '.join(p['files_written'])}")
                lines.append("")
            prev_section = "\n".join(lines)

        base = agent.system_prompt or SYSTEM_PROMPT
        try:
            return base.format(
                agent_name=agent.name,
                role=agent.role,
                authority_level=agent.authority_level,
                project_goal=project_goal,
                official_decisions="\n".join(f"- {d}" for d in decisions) or "None.",
                task_objective=task.objective,
                constraints="\n".join(f"- {c}" for c in (task.constraints or [])) or "None.",
                acceptance_criteria="\n".join(f"- {c}" for c in (task.acceptance_criteria or [])) or "None.",
                prev_work_section=prev_section,
            )
        except KeyError:
            return base

    async def _save_file_artifacts(
        self,
        files: dict[str, str],
        run_id: uuid.UUID,
        task_id: uuid.UUID,
        agent_id: uuid.UUID,
        db: "AsyncSession",
    ) -> list[str]:
        """Save text-based code files as RunArtifacts."""
        import mimetypes
        from app.config import settings
        from app.models.run_artifact import RunArtifact

        storage_base = Path(settings.STORAGE_LOCAL_PATH) / "run_artifacts" / str(run_id)
        storage_base.mkdir(parents=True, exist_ok=True)
        written = []

        for filename, content in files.items():
            safe = Path(filename).name
            if not safe or not content.strip():
                continue
            dest = storage_base / safe
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Deduplicate
            if dest.exists():
                stem, sfx, c = Path(safe).stem, Path(safe).suffix, 2
                while dest.exists():
                    safe = f"{stem}_{c}{sfx}"; dest = storage_base / safe; c += 1
            dest.write_text(content, encoding="utf-8")
            ct, _ = mimetypes.guess_type(safe)
            db.add(RunArtifact(
                run_id=run_id, task_id=task_id, agent_id=agent_id,
                filename=safe,
                storage_path=f"run_artifacts/{run_id}/{safe}",
                content_type=ct or "text/plain",
                size_bytes=len(content.encode()),
                description=None,
            ))
            written.append(safe)

        if written:
            await db.flush()
        return written

    async def _save_binary_artifacts(
        self,
        files: dict[str, bytes],
        run_id: uuid.UUID,
        task_id: uuid.UUID,
        agent_id: uuid.UUID,
        db: "AsyncSession",
    ) -> list[str]:
        """Save binary files produced inside the sandbox as RunArtifacts."""
        import mimetypes
        from app.config import settings
        from app.models.run_artifact import RunArtifact

        storage_base = Path(settings.STORAGE_LOCAL_PATH) / "run_artifacts" / str(run_id)
        storage_base.mkdir(parents=True, exist_ok=True)
        written = []

        for filename, data in files.items():
            safe = Path(filename).name
            if not safe:
                continue
            dest = storage_base / safe
            dest.write_bytes(data)
            ct, _ = mimetypes.guess_type(safe)
            db.add(RunArtifact(
                run_id=run_id, task_id=task_id, agent_id=agent_id,
                filename=safe,
                storage_path=f"run_artifacts/{run_id}/{safe}",
                content_type=ct or "application/octet-stream",
                size_bytes=len(data),
                description="Output from sandbox execution",
            ))
            written.append(safe)

        if written:
            await db.flush()
        return written


# ── Module-level helpers ──────────────────────────────────────────────────────

def _extract_code_blocks(content: str) -> dict[str, str]:
    """
    Extract named code blocks from LLM response text.

    Returns {filename: content} for blocks tagged with a filename,
    or {output_N.ext: content} for blocks tagged with a language only.
    """
    result: dict[str, str] = {}
    lang_counter: dict[str, int] = {}

    for m in re.finditer(r"```([^\n`]+)\n(.*?)```", content, re.DOTALL):
        tag  = m.group(1).strip()
        body = m.group(2)
        if not body.strip():
            continue

        if "." in tag or tag.lower() in ("dockerfile", "makefile", "gemfile", "procfile"):
            filename = tag
        else:
            ext = _LANG_EXT.get(tag.lower(), f".{tag.lower()}" if tag else ".txt")
            n   = lang_counter.get(tag, 0) + 1
            lang_counter[tag] = n
            filename = f"output{ext}" if n == 1 else f"output_{n}{ext}"

        result[filename] = body

    return result


def _best_image_model(provider_type: str) -> str:
    return {
        "openai":  "dall-e-3",
        "gemini":  "imagen-3.0-generate-001",
        "google":  "imagen-3.0-generate-001",
    }.get(provider_type, "dall-e-3")


agent_runner = AgentRunner()
