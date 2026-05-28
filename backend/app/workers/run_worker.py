"""
Run Worker — drives a complete project run from planning to final output.

Flow:
  1. Planning   — supervisor creates a task breakdown
  2. Execution  — each worker agent runs its task via the provider API
  3. Review     — a reviewer agent checks all outputs
  4. Synthesis  — supervisor consolidates everything into run.final_output
  5. Completed  — final result is stored; SSE stream closes

Cross-agent context:
  Each worker receives accumulated outputs from all previously completed
  workers so agents can build on each other's work.

Task types:
  The supervisor marks tasks with type='image_generation' in the plan.
  The worker calls the provider's image API for those tasks; all others
  go through the standard chat/completions API.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="app.workers.run_worker.execute_run",
    max_retries=0,
    acks_late=True,
)
def execute_run(self, run_id: str):
    asyncio.run(_execute_run(uuid.UUID(run_id)))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_emitter(db, project_id, run_id, actor_id: str, task_id=None):
    """Async callable(event_type, payload) that persists + broadcasts a RunEvent."""
    from app.events.run_event_store import append_event

    async def emit(event_type: str, payload: dict) -> None:
        await append_event(
            db=db, project_id=project_id, run_id=run_id,
            event_type=event_type, actor_type="agent", actor_id=actor_id,
            payload=payload, task_id=task_id,
        )
    return emit


def _is_image_task(task) -> bool:
    """Return True if the supervisor explicitly marked this as an image-generation task."""
    return (task.input_context or {}).get("type") == "image_generation"


def _extract_task_plans(text: str) -> list[dict]:
    """
    Extract the task list from the supervisor's free-form planning response.
    Tries JSON code blocks first, then bare JSON in the text.
    """
    import json, re
    if not text:
        return []

    for m in re.finditer(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE):
        snippet = m.group(1).strip()
        try:
            parsed = json.loads(snippet)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                for key in ("tasks", "plan", "steps", "items"):
                    if isinstance(parsed.get(key), list):
                        return parsed[key]
                return [parsed]
        except json.JSONDecodeError:
            continue

    for pattern in (r'\{[\s\S]*\}', r'\[[\s\S]*\]'):
        m = re.search(pattern, text)
        if m:
            try:
                parsed = json.loads(m.group())
                if isinstance(parsed, list):
                    return parsed
                if isinstance(parsed, dict):
                    for key in ("tasks", "plan", "steps", "items"):
                        if isinstance(parsed.get(key), list):
                            return parsed[key]
            except json.JSONDecodeError:
                continue
    return []


# ── Core execution ────────────────────────────────────────────────────────────

async def _execute_run(run_id: uuid.UUID):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.database import AsyncSessionLocal
    from app.models.run import Run
    from app.models.agent import Agent
    from app.models.task import Task
    from app.models.project import Project
    from app.models.decision import Decision
    from app.events.run_event_store import append_event
    from app.events.sse_manager import broadcast, close_run_stream
    from app.orchestrator.agent_runner import agent_runner

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Run).where(Run.id == run_id))
        run = result.scalar_one_or_none()
        if not run or run.status in ("cancelled", "completed", "failed"):
            return

        proj = (await db.execute(select(Project).where(Project.id == run.project_id))).scalar_one_or_none()
        if not proj:
            return

        try:
            supervisor = await _get_agent(db, run.project_id, "super")
            if not supervisor:
                raise ValueError("No supervisor agent found for project")

            decisions = [
                d.decision for d in (
                    await db.execute(
                        select(Decision)
                        .where(Decision.project_id == run.project_id, Decision.status == "approved")
                        .order_by(Decision.created_at.desc()).limit(20)
                    )
                ).scalars().all()
            ]

            tasks: list[tuple[Task, Agent | None]] = []
            accumulated: list[dict] = []

            # ── Detect retry: planning_done means tasks already exist in DB ────
            is_retry = run.state_snapshot.get("planning_done", False)

            if is_retry:
                # ── RETRY PATH: skip planning, resume from failed tasks ───────
                run.status = "agent_execution"
                run.current_phase = "agent_execution"
                await db.flush()
                await broadcast(str(run_id), "run.phase_changed", {"phase": "agent_execution"})

                worker_task_ids = [
                    uuid.UUID(t) for t in run.state_snapshot.get("worker_task_ids", [])
                ]
                existing_result = await db.execute(
                    select(Task)
                    .where(Task.id.in_(worker_task_ids))
                    .order_by(Task.sequence_order)
                )
                for task in existing_result.scalars().all():
                    agent = None
                    if task.assigned_agent_id:
                        r = await db.execute(
                            select(Agent)
                            .where(Agent.id == task.assigned_agent_id)
                            .options(selectinload(Agent.model))
                        )
                        agent = r.scalar_one_or_none()
                    tasks.append((task, agent))

                # Collect outputs from already-completed tasks for context
                from app.models.agent_output import AgentOutput
                for task, _ in tasks:
                    if task.status == "output_ready":
                        out_result = await db.execute(
                            select(AgentOutput)
                            .where(
                                AgentOutput.task_id == task.id,
                                AgentOutput.status != "superseded",
                            )
                            .order_by(AgentOutput.created_at.desc())
                            .limit(1)
                        )
                        output = out_result.scalar_one_or_none()
                        if output:
                            out = output.output or {}
                            accumulated.append({
                                "task_id": str(task.id),
                                "title": task.title,
                                "summary": str(out.get("raw_content") or out.get("summary", ""))[:800],
                                "files_written": out.get("files_written", []),
                                "model": output.model_name_used or "unknown",
                            })

                pending = sum(1 for t, _ in tasks if t.status != "output_ready")
                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="run.retry_started",
                    actor_type="service", actor_id="orchestrator",
                    payload={
                        "retry_count": run.retry_count,
                        "total_tasks": len(tasks),
                        "already_done": len(accumulated),
                        "pending": pending,
                        "message": (
                            f"Retry #{run.retry_count} — resuming from task "
                            f"{len(accumulated) + 1}/{len(tasks)}"
                        ),
                    },
                )

            else:
                # ── FRESH RUN: planning + task assignment ─────────────────────
                run.status = "planning"
                run.current_phase = "planning"
                await db.flush()
                await broadcast(str(run_id), "run.phase_changed", {"phase": "planning"})

                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="supervisor.planning",
                    actor_type="agent", actor_id=str(supervisor.id),
                    payload={
                        "agent_name": supervisor.name,
                        "user_request": run.user_request[:400],
                        "message": f"{supervisor.name} is creating an execution plan…",
                    },
                )

                planning_task = Task(
                    project_id=run.project_id, run_id=run.id,
                    title="Create execution plan",
                    objective=(
                        f"Create a task plan for this request:\n\n{run.user_request}\n\n"
                        "Return a JSON object with a 'tasks' array. Each task:\n"
                        "  - title: short name\n"
                        "  - objective: what the agent should produce (be specific and detailed)\n"
                        "  - priority: high | medium | low\n"
                        "  - suggested_agent_role: worker | reviewer | super\n"
                        "  - type: 'image_generation' ONLY if this task must call the image API\n"
                        "    (set this for: generate/create image, picture, photo, artwork, illustration)\n"
                        "  - acceptance_criteria: list of strings\n"
                        "  - constraints: list of strings\n\n"
                        "Rules:\n"
                        "- One focused deliverable per task\n"
                        "- For software: break into logical components (each agent writes complete files)\n"
                        "- For image requests: one task per image, type='image_generation', "
                        "objective = the complete image prompt\n"
                        "- Do NOT add unnecessary analysis/planning sub-tasks"
                    ),
                    status="running", priority="high",
                    acceptance_criteria=["Return JSON task plan"],
                )
                db.add(planning_task)
                await db.flush()

                plan_result = await agent_runner.execute_task(
                    task=planning_task, agent=supervisor, db=db,
                    official_decisions=decisions,
                    project_goal=proj.goal or run.user_request,
                    run_id=run.id,
                    on_event=_make_emitter(db, run.project_id, run.id, str(supervisor.id), planning_task.id),
                )
                planning_task.status = "approved"

                plan_data = plan_result["output"]
                raw_plan = plan_data.get("raw_content", "")
                task_plans = _extract_task_plans(raw_plan) or []

                if not task_plans:
                    task_plans = [{
                        "title": "Execute request",
                        "objective": run.user_request,
                        "priority": "high",
                        "suggested_agent_role": "worker",
                        "acceptance_criteria": ["Complete the user's request"],
                        "constraints": [],
                    }]

                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="supervisor.plan_ready",
                    actor_type="agent", actor_id=str(supervisor.id),
                    payload={
                        "agent_name": supervisor.name,
                        "task_count": len(task_plans),
                        "tasks": [
                            {
                                "title": str(tp.get("title", ""))[:100],
                                "type": tp.get("type", "text"),
                                "priority": tp.get("priority", "medium"),
                            }
                            for tp in task_plans[:10]
                        ],
                        "message": f"{supervisor.name} created plan: {len(task_plans)} task(s)",
                    },
                )

                # ── Task assignment ───────────────────────────────────────────
                run.status = "task_assignment"
                run.current_phase = "task_assignment"
                await db.flush()

                for i, tp in enumerate(task_plans[:20]):
                    if isinstance(tp, str):
                        tp = {"title": tp, "objective": tp}

                    task_type = tp.get("type", "")
                    agent = await _get_agent(db, run.project_id, tp.get("suggested_agent_role", "worker"))
                    ctx = {"type": task_type} if task_type else None

                    task = Task(
                        project_id=run.project_id, run_id=run.id,
                        title=str(tp.get("title", f"Task {i+1}"))[:512],
                        objective=str(tp.get("objective", tp.get("title", ""))),
                        assigned_agent_id=agent.id if agent else None,
                        status="assigned" if agent else "pending",
                        priority=tp.get("priority", "medium"),
                        sequence_order=i,
                        constraints=tp.get("constraints") or [],
                        acceptance_criteria=tp.get("acceptance_criteria") or [],
                        input_context=ctx,
                    )
                    db.add(task)
                    tasks.append((task, agent))

                await db.flush()

                for task, agent in tasks:
                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="task.assigned",
                        actor_type="service", actor_id="orchestrator",
                        payload={
                            "task_id": str(task.id),
                            "task_title": task.title,
                            "task_type": (task.input_context or {}).get("type", "text"),
                            "agent_name": agent.name if agent else "unassigned",
                            "priority": task.priority,
                            "message": f"'{task.title}' → {agent.name if agent else 'unassigned'}",
                        },
                        task_id=task.id,
                    )

                # Persist worker task IDs so retries can skip planning
                run.state_snapshot = {
                    **run.state_snapshot,
                    "planning_done": True,
                    "worker_task_ids": [str(task.id) for task, _ in tasks],
                }
                await db.flush()

                # ── 3. Agent execution ────────────────────────────────────────
                run.status = "agent_execution"
                run.current_phase = "agent_execution"
                await db.flush()
                await broadcast(str(run_id), "run.phase_changed", {"phase": "agent_execution"})

            for task, agent in tasks:
                # Skip tasks already completed on a previous attempt
                if task.status == "output_ready":
                    continue

                await db.refresh(run)
                if run.status in ("paused_by_human", "cancelled"):
                    logger.info("Run %s stopped during execution", run_id)
                    return

                if not agent:
                    task.status = "rejected"
                    task.completed_at = datetime.now(timezone.utc)
                    continue

                # Inject accumulated prior work into this task's context
                if accumulated:
                    existing = task.input_context or {}
                    task.input_context = {**existing, "previous_task_outputs": accumulated.copy()}
                    await db.flush()

                # Reload agent fresh
                agent = (await db.execute(
                    select(Agent).where(Agent.id == task.assigned_agent_id)
                    .options(selectinload(Agent.model))
                )).scalar_one_or_none()
                if not agent:
                    task.status = "rejected"
                    continue

                model_name = (await db.execute(
                    select(__import__("app.models.model", fromlist=["Model"]).Model)
                    .where(__import__("app.models.model", fromlist=["Model"]).Model.id == agent.model_id)
                )).scalar_one_or_none()
                model_name = model_name.model_name if model_name else "unknown"

                task.status = "running"
                await db.flush()

                is_img = _is_image_task(task)
                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="task.started",
                    actor_type="agent", actor_id=str(agent.id),
                    payload={
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "task_type": "image_generation" if is_img else "text",
                        "agent_name": agent.name,
                        "model": model_name,
                        "message": f"{agent.name} started: '{task.title}'"
                                   + (" [image]" if is_img else ""),
                    },
                    task_id=task.id,
                )

                emitter = _make_emitter(db, run.project_id, run.id, str(agent.id), task.id)

                try:
                    if is_img:
                        output = await agent_runner.execute_image_task(
                            task=task, agent=agent, db=db,
                            run_id=run.id, on_event=emitter,
                        )
                    else:
                        output = await agent_runner.execute_task(
                            task=task, agent=agent, db=db,
                            official_decisions=decisions,
                            project_goal=proj.goal or run.user_request,
                            run_id=run.id, on_event=emitter,
                        )

                    task.status = "output_ready"
                    task.completed_at = datetime.now(timezone.utc)
                    out = output["output"]
                    files = out.get("files_written", [])
                    actual_model = (output.get("response") and output["response"].model) or model_name

                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="task.output_ready",
                        actor_type="agent", actor_id=str(agent.id),
                        payload={
                            "task_id": str(task.id),
                            "task_title": task.title,
                            "output_id": output["output_id"],
                            "summary": str(out.get("summary", ""))[:400],
                            "files_written": files,
                            "model": actual_model,
                            "message": f"{agent.name} done: '{task.title}'"
                                       + (f" — {len(files)} file(s)" if files else ""),
                        },
                        task_id=task.id,
                    )

                    # Accumulate for the next agent's context
                    accumulated.append({
                        "task_id": str(task.id),
                        "title": task.title,
                        "summary": str(out.get("raw_content") or out.get("summary", ""))[:800],
                        "files_written": files,
                        "model": actual_model,
                    })

                except Exception as exc:
                    logger.error("Task %s failed: %s", task.id, exc)
                    task.status = "rejected"
                    task.completed_at = datetime.now(timezone.utc)
                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="task.failed",
                        actor_type="service", actor_id="orchestrator",
                        payload={
                            "task_id": str(task.id),
                            "task_title": task.title,
                            "error": str(exc)[:500],
                            "message": f"'{task.title}' failed: {str(exc)[:200]}",
                        },
                        task_id=task.id,
                    )

                await db.flush()

            # ── 4. Review ─────────────────────────────────────────────────────
            reviewer_summary = ""
            if accumulated:
                run.status = "review"
                run.current_phase = "review"
                await db.flush()
                await broadcast(str(run_id), "run.phase_changed", {"phase": "review"})

                try:
                    reviewer = await _get_agent(db, run.project_id, "reviewer") \
                               or await _get_agent(db, run.project_id, "worker")

                    if reviewer:
                        await append_event(
                            db=db, project_id=run.project_id, run_id=run.id,
                            event_type="review.started",
                            actor_type="agent", actor_id=str(reviewer.id),
                            payload={
                                "agent_name": reviewer.name,
                                "message": f"{reviewer.name} is reviewing {len(accumulated)} task(s)…",
                            },
                        )

                        review_task = Task(
                            project_id=run.project_id, run_id=run.id,
                            title="Review all outputs",
                            objective=(
                                f"Review the outputs from all agents for this request:\n\n"
                                f"{run.user_request}\n\n"
                                "Assess completeness, accuracy, and consistency. "
                                "Note any gaps or issues. Be concise."
                            ),
                            status="running", priority="high",
                            input_context={"previous_task_outputs": accumulated},
                        )
                        db.add(review_task)
                        await db.flush()

                        review_result = await agent_runner.execute_task(
                            task=review_task, agent=reviewer, db=db,
                            official_decisions=decisions,
                            project_goal=proj.goal or run.user_request,
                            run_id=run.id,
                            on_event=_make_emitter(db, run.project_id, run.id, str(reviewer.id), review_task.id),
                        )
                        review_task.status = "approved"
                        reviewer_summary = str(review_result["output"].get("summary", ""))[:600]

                        await append_event(
                            db=db, project_id=run.project_id, run_id=run.id,
                            event_type="review.completed",
                            actor_type="agent", actor_id=str(reviewer.id),
                            payload={
                                "agent_name": reviewer.name,
                                "summary": reviewer_summary,
                                "message": f"{reviewer.name} completed review",
                            },
                            task_id=review_task.id,
                        )
                        await db.flush()

                        if reviewer_summary:
                            accumulated.append({
                                "task_id": "review",
                                "title": "Reviewer Assessment",
                                "summary": reviewer_summary,
                                "files_written": [],
                            })

                except Exception as exc:
                    logger.error("Review phase failed (non-fatal): %s", exc)

            # ── 5. Synthesis → final output ───────────────────────────────────
            if accumulated:
                try:
                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="synthesis.started",
                        actor_type="agent", actor_id=str(supervisor.id),
                        payload={
                            "agent_name": supervisor.name,
                            "message": f"{supervisor.name} is synthesizing the final answer…",
                        },
                    )

                    synthesis_task = Task(
                        project_id=run.project_id, run_id=run.id,
                        title="Synthesize final answer",
                        objective=(
                            f"Synthesize all agent outputs into a clear final answer for:\n\n"
                            f"{run.user_request}\n\n"
                            "Write a complete, direct response to the user. "
                            "Include what was produced, key findings, and any important notes. "
                            "If files were produced, list them. "
                            "Do NOT just repeat what each agent said — give one coherent answer."
                        ),
                        status="running", priority="high",
                        input_context={"previous_task_outputs": accumulated},
                    )
                    db.add(synthesis_task)
                    await db.flush()

                    synth_result = await agent_runner.execute_task(
                        task=synthesis_task, agent=supervisor, db=db,
                        official_decisions=decisions,
                        project_goal=proj.goal or run.user_request,
                        run_id=run.id,
                        on_event=_make_emitter(db, run.project_id, run.id, str(supervisor.id), synthesis_task.id),
                    )
                    synthesis_task.status = "approved"
                    synth_out = synth_result["output"]

                    run.final_output = {
                        "summary": synth_out.get("summary", ""),
                        "raw_content": synth_out.get("raw_content", ""),
                    }
                    await db.flush()

                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="synthesis.completed",
                        actor_type="agent", actor_id=str(supervisor.id),
                        payload={
                            "agent_name": supervisor.name,
                            "summary": str(synth_out.get("summary", ""))[:600],
                            "message": f"{supervisor.name} — final answer ready",
                        },
                        task_id=synthesis_task.id,
                    )
                    await db.flush()

                except Exception as exc:
                    logger.error("Synthesis failed (non-fatal): %s", exc)

            # ── 6. Completed ──────────────────────────────────────────────────
            done  = sum(1 for t, _ in tasks if t.status == "output_ready")
            failed = sum(1 for t, _ in tasks if t.status in ("rejected", "failed"))

            run.status = "completed"
            run.current_phase = "completed"
            run.completed_at = datetime.now(timezone.utc)
            await db.flush()

            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="run.completed",
                actor_type="service", actor_id="orchestrator",
                payload={
                    "completed_tasks": done,
                    "failed_tasks": failed,
                    "total_tasks": len(tasks),
                    "has_final_output": run.final_output is not None,
                    "message": f"Run complete — {done}/{len(tasks)} tasks"
                               + (f", {failed} failed" if failed else "")
                               + (" · final answer ready" if run.final_output else ""),
                },
            )
            await close_run_stream(str(run_id))
            await db.commit()

        except Exception as exc:
            logger.exception("Run %s unhandled error: %s", run_id, exc)
            run.status = "failed"
            run.error_message = str(exc)[:2048]
            run.completed_at = datetime.now(timezone.utc)
            await db.flush()
            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="run.failed",
                actor_type="service", actor_id="orchestrator",
                payload={"error": str(exc)[:500], "message": f"Run failed: {str(exc)[:200]}"},
            )
            await close_run_stream(str(run_id))
            await db.commit()


async def _get_agent(db, project_id: uuid.UUID, preferred_role: str):
    """Get an active agent by preferred authority level, fall back to any worker."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models.agent import Agent

    r = await db.execute(
        select(Agent).where(
            Agent.project_id == project_id,
            Agent.authority_level == preferred_role,
            Agent.is_active.is_(True),
        ).options(selectinload(Agent.model)).limit(1)
    )
    agent = r.scalar_one_or_none()
    if not agent and preferred_role != "super":
        r = await db.execute(
            select(Agent).where(
                Agent.project_id == project_id,
                Agent.is_active.is_(True),
                Agent.authority_level != "super",
            ).options(selectinload(Agent.model)).limit(1)
        )
        agent = r.scalar_one_or_none()
    return agent
