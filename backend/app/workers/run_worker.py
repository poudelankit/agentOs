"""
Run Worker — executes a complete project run through all phases.
Follows the main orchestrator flow defined in the blueprint.

Phase order:
  planning → task_assignment → agent_execution → review → synthesis → completed

Cross-agent communication:
  Each worker receives the accumulated outputs of all previously-completed
  workers in task.input_context["previous_task_outputs"].  The reviewer sees
  ALL worker outputs.  The supervisor's final synthesis sees all worker outputs
  + the reviewer's assessment and stores the result in run.final_output.

Real-time SSE:
  append_event() auto-publishes every DB event to Redis so uvicorn SSE
  subscribers receive it instantly.  standalone broadcast() calls are used
  only for phase-change signals that have no DB counterpart.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


# ── Celery task ───────────────────────────────────────────────────────────────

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
    """
    Return an async callable(event_type, payload) that persists the RunEvent
    to the DB (which also auto-broadcasts to Redis/SSE via append_event).
    Ready to pass as `on_event` to agent_runner.execute_task().
    """
    from app.events.run_event_store import append_event

    async def emit(event_type: str, payload: dict) -> None:
        await append_event(
            db=db,
            project_id=project_id,
            run_id=run_id,
            event_type=event_type,
            actor_type="agent",
            actor_id=actor_id,
            payload=payload,
            task_id=task_id,
        )

    return emit


# ── Core run execution ────────────────────────────────────────────────────────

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
            logger.info("Run %s not executable (status=%s)", run_id, run.status if run else "missing")
            return

        proj_result = await db.execute(select(Project).where(Project.id == run.project_id))
        project = proj_result.scalar_one_or_none()
        if not project:
            return

        try:
            # ── Phase: Planning ──────────────────────────────────────────────
            run.status = "planning"
            run.current_phase = "planning"
            await db.flush()
            await broadcast(str(run_id), "run.phase_changed", {"phase": "planning"})

            # Find the supervisor agent
            sup_result = await db.execute(
                select(Agent).where(
                    Agent.project_id == run.project_id,
                    Agent.authority_level == "super",
                    Agent.is_active.is_(True),
                ).options(selectinload(Agent.model)).limit(1)
            )
            supervisor = sup_result.scalar_one_or_none()

            if not supervisor:
                raise ValueError("No supervisor agent found for project")

            # Load official decisions for context
            dec_result = await db.execute(
                select(Decision).where(
                    Decision.project_id == run.project_id,
                    Decision.status == "approved",
                ).order_by(Decision.created_at.desc()).limit(20)
            )
            decisions = [d.decision for d in dec_result.scalars().all()]

            # ── Emit: supervisor begins planning ─────────────────────────────
            # (append_event auto-broadcasts to SSE via Redis)
            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="supervisor.planning",
                actor_type="agent", actor_id=str(supervisor.id),
                payload={
                    "agent_name": supervisor.name,
                    "agent_role": supervisor.authority_level,
                    "user_request": run.user_request[:500],
                    "message": (
                        f"{supervisor.name} is analyzing your request "
                        f"and creating an execution plan…"
                    ),
                },
            )

            # Create the planning task
            planning_task = Task(
                project_id=run.project_id,
                run_id=run.id,
                title="Create execution plan",
                objective=(
                    f"Break down this user request into concrete tasks:\n\n{run.user_request}\n\n"
                    "Return a JSON plan with a 'tasks' array. Each task must have: "
                    "'title', 'objective', 'priority' (high/medium/low), "
                    "'acceptance_criteria' (list), 'constraints' (list), "
                    "and 'suggested_agent_role' (worker/reviewer/super)."
                ),
                status="running",
                priority="high",
                acceptance_criteria=["Return structured task plan"],
            )
            db.add(planning_task)
            await db.flush()

            # ── Execute planning: supervisor → LLM ────────────────────────────
            supervisor_emitter = _make_emitter(
                db, run.project_id, run.id, str(supervisor.id), planning_task.id
            )
            plan_result = await agent_runner.execute_task(
                task=planning_task,
                agent=supervisor,
                db=db,
                official_decisions=decisions,
                project_goal=project.goal or run.user_request,
                run_id=run.id,
                on_event=supervisor_emitter,
            )
            planning_task.status = "approved"

            plan_data = plan_result["output"]
            task_plans = plan_data.get("tasks", plan_data.get("findings", []))

            # If supervisor returned text-only, create a single default task
            if not isinstance(task_plans, list) or not task_plans:
                task_plans = [
                    {
                        "title": "Execute user request",
                        "objective": run.user_request,
                        "priority": "high",
                        "acceptance_criteria": ["Complete the user's request"],
                        "constraints": [],
                        "suggested_agent_role": "worker",
                    }
                ]

            # ── Emit: supervisor plan is ready ────────────────────────────────
            plan_tasks_summary = [
                {
                    "title": str(tp.get("title", tp) if isinstance(tp, dict) else tp)[:120],
                    "priority": tp.get("priority", "medium") if isinstance(tp, dict) else "medium",
                    "suggested_role": tp.get("suggested_agent_role", "worker") if isinstance(tp, dict) else "worker",
                    "objective": str(tp.get("objective", ""))[:200] if isinstance(tp, dict) else "",
                }
                for tp in task_plans[:10]
            ]
            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="supervisor.plan_ready",
                actor_type="agent", actor_id=str(supervisor.id),
                payload={
                    "agent_name": supervisor.name,
                    "task_count": len(task_plans),
                    "tasks": plan_tasks_summary,
                    "summary": str(plan_data.get("summary", ""))[:500],
                    "message": (
                        f"{supervisor.name} created a plan with "
                        f"{len(task_plans)} task{'s' if len(task_plans) != 1 else ''}"
                    ),
                },
            )

            # ── Phase: Task Assignment ────────────────────────────────────────
            run.status = "task_assignment"
            run.current_phase = "task_assignment"
            await db.flush()

            tasks: list[tuple[Task, Agent | None]] = []
            for i, tp in enumerate(task_plans[:20]):
                if isinstance(tp, str):
                    tp = {"title": tp, "objective": tp}

                agent = await _select_agent(
                    db=db,
                    project_id=run.project_id,
                    suggested_role=tp.get("suggested_agent_role", "worker"),
                )

                task = Task(
                    project_id=run.project_id,
                    run_id=run.id,
                    title=str(tp.get("title", f"Task {i+1}"))[:512],
                    objective=str(tp.get("objective", tp.get("title", ""))),
                    assigned_agent_id=agent.id if agent else None,
                    status="assigned" if agent else "pending",
                    priority=tp.get("priority", "medium"),
                    sequence_order=i,
                    constraints=tp.get("constraints", []),
                    acceptance_criteria=tp.get("acceptance_criteria", []),
                )
                db.add(task)
                tasks.append((task, agent))

            await db.flush()

            # ── Emit: one event per task assignment ───────────────────────────
            for task, agent in tasks:
                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="task.assigned",
                    actor_type="service", actor_id="orchestrator",
                    payload={
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "task_objective": task.objective[:400],
                        "priority": task.priority,
                        "constraints": task.constraints[:3] if task.constraints else [],
                        "acceptance_criteria": task.acceptance_criteria[:3] if task.acceptance_criteria else [],
                        "agent_name": agent.name if agent else "unassigned",
                        "agent_role": agent.authority_level if agent else "none",
                        "message": (
                            f"'{task.title}' → {agent.name if agent else 'unassigned'}"
                            f" ({task.priority} priority)"
                        ),
                    },
                    task_id=task.id,
                )

            # ── Phase: Agent Execution ────────────────────────────────────────
            run.status = "agent_execution"
            run.current_phase = "agent_execution"
            await db.flush()
            await broadcast(str(run_id), "run.phase_changed", {"phase": "agent_execution"})

            # Accumulated worker outputs — passed as context to each subsequent worker
            accumulated_outputs: list[dict] = []

            for task, agent in tasks:
                # Check for pause/cancel
                await db.refresh(run)
                if run.status in ("paused_by_human", "cancelled"):
                    logger.info("Run %s paused/cancelled during execution", run_id)
                    return

                if not task.assigned_agent_id or not agent:
                    task.status = "rejected"
                    task.completed_at = datetime.now(timezone.utc)
                    continue

                # ── Inject prior agent outputs into this task's context ────────
                if accumulated_outputs:
                    task.input_context = {"previous_task_outputs": accumulated_outputs.copy()}
                    await db.flush()

                # Reload agent with model (may have been loaded without model relationship)
                agent_res = await db.execute(
                    select(Agent).where(Agent.id == task.assigned_agent_id)
                    .options(selectinload(Agent.model))
                )
                agent = agent_res.scalar_one_or_none()
                if not agent:
                    task.status = "rejected"
                    continue

                # Resolve model name for events
                from app.models.model import Model as ModelOrm
                model_res = await db.execute(
                    select(ModelOrm).where(ModelOrm.id == agent.model_id)
                )
                _model_orm = model_res.scalar_one_or_none()
                _model_name = _model_orm.model_name if _model_orm else "unknown"

                task.status = "running"
                await db.flush()

                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="task.started",
                    actor_type="agent", actor_id=str(agent.id),
                    payload={
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "agent_name": agent.name,
                        "agent_role": agent.authority_level,
                        "model": _model_name,
                        "prior_context_count": len(accumulated_outputs),
                        "message": (
                            f"{agent.name} ({_model_name}) started: '{task.title}'"
                            + (
                                f" (building on {len(accumulated_outputs)} prior task"
                                f"{'s' if len(accumulated_outputs) != 1 else ''})"
                                if accumulated_outputs else ""
                            )
                        ),
                    },
                    task_id=task.id,
                )

                # Emitter scoped to this task (persists + broadcasts via Redis)
                task_emitter = _make_emitter(
                    db, run.project_id, run.id, str(agent.id), task.id
                )

                try:
                    output = await agent_runner.execute_task(
                        task=task,
                        agent=agent,
                        db=db,
                        official_decisions=decisions,
                        project_goal=project.goal or run.user_request,
                        run_id=run.id,
                        on_event=task_emitter,
                    )
                    task.status = "output_ready"
                    task.completed_at = datetime.now(timezone.utc)

                    out_data = output["output"]
                    actual_model = output["response"].model if output.get("response") else _model_name

                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="task.output_ready",
                        actor_type="agent", actor_id=str(agent.id),
                        payload={
                            "task_id": str(task.id),
                            "task_title": task.title,
                            "output_id": output["output_id"],
                            "summary": str(out_data.get("summary", ""))[:300],
                            "confidence": out_data.get("confidence"),
                            "needs_review": out_data.get("needs_review", False),
                            "model": actual_model,
                            "findings_count": len(out_data.get("findings", [])),
                            "message": (
                                f"{agent.name} completed '{task.title}' "
                                f"(confidence: {int((out_data.get('confidence') or 0) * 100)}%)"
                            ),
                        },
                        task_id=task.id,
                    )

                    # ── Accumulate for subsequent workers ──────────────────────
                    accumulated_outputs.append({
                        "task_id": str(task.id),
                        "title": task.title,
                        "summary": str(out_data.get("summary", ""))[:600],
                        "findings": (out_data.get("findings") or [])[:6],
                        "recommendations": (out_data.get("recommendations") or [])[:4],
                        "risks": (out_data.get("risks") or [])[:3],
                        "confidence": out_data.get("confidence"),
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
                            "agent_name": agent.name,
                            "message": f"Task '{task.title}' failed: {str(exc)[:200]}",
                        },
                        task_id=task.id,
                    )

                await db.flush()

            # ── Phase: Review ────────────────────────────────────────────────
            reviewer_output_data: dict = {}
            if accumulated_outputs:
                run.status = "review"
                run.current_phase = "review"
                await db.flush()
                await broadcast(str(run_id), "run.phase_changed", {"phase": "review"})

                try:
                    reviewer = await _select_agent(
                        db=db, project_id=run.project_id, suggested_role="reviewer"
                    )
                    if not reviewer:
                        reviewer = await _select_agent(
                            db=db, project_id=run.project_id, suggested_role="worker"
                        )

                    if reviewer:
                        await append_event(
                            db=db, project_id=run.project_id, run_id=run.id,
                            event_type="review.started",
                            actor_type="agent", actor_id=str(reviewer.id),
                            payload={
                                "agent_name": reviewer.name,
                                "agent_role": reviewer.authority_level,
                                "task_count": len(accumulated_outputs),
                                "message": (
                                    f"{reviewer.name} is reviewing all "
                                    f"{len(accumulated_outputs)} task output"
                                    f"{'s' if len(accumulated_outputs) != 1 else ''}…"
                                ),
                            },
                        )

                        review_task = Task(
                            project_id=run.project_id,
                            run_id=run.id,
                            title="Review all agent outputs",
                            objective=(
                                f"Review the outputs from all worker agents for this request:\n\n"
                                f"{run.user_request}\n\n"
                                "Assess: completeness, accuracy, consistency, gaps, and contradictions. "
                                "Identify which findings are most reliable and which need more scrutiny. "
                                "Your 'summary' should be a critical assessment, not a repeat of the work. "
                                "List any deviation_flags for contradictions or quality issues."
                            ),
                            status="running",
                            priority="high",
                            input_context={"previous_task_outputs": accumulated_outputs},
                            acceptance_criteria=["Provide critical review of all worker outputs"],
                        )
                        db.add(review_task)
                        await db.flush()

                        review_emitter = _make_emitter(
                            db, run.project_id, run.id, str(reviewer.id), review_task.id
                        )
                        review_result = await agent_runner.execute_task(
                            task=review_task,
                            agent=reviewer,
                            db=db,
                            official_decisions=decisions,
                            project_goal=project.goal or run.user_request,
                            run_id=run.id,
                            on_event=review_emitter,
                        )
                        review_task.status = "approved"
                        reviewer_output_data = review_result["output"]

                        await append_event(
                            db=db, project_id=run.project_id, run_id=run.id,
                            event_type="review.completed",
                            actor_type="agent", actor_id=str(reviewer.id),
                            payload={
                                "agent_name": reviewer.name,
                                "summary": str(reviewer_output_data.get("summary", ""))[:500],
                                "deviation_flags": (reviewer_output_data.get("deviation_flags") or [])[:5],
                                "confidence": reviewer_output_data.get("confidence"),
                                "message": f"{reviewer.name} completed review",
                            },
                            task_id=review_task.id,
                        )
                        await db.flush()

                except Exception as exc:
                    logger.error("Review phase failed (non-fatal): %s", exc)

            # ── Phase: Synthesis ─────────────────────────────────────────────
            if accumulated_outputs:
                try:
                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="synthesis.started",
                        actor_type="agent", actor_id=str(supervisor.id),
                        payload={
                            "agent_name": supervisor.name,
                            "agent_role": supervisor.authority_level,
                            "worker_count": len(accumulated_outputs),
                            "has_review": bool(reviewer_output_data),
                            "message": (
                                f"{supervisor.name} is synthesizing the final answer from "
                                f"{len(accumulated_outputs)} worker output"
                                f"{'s' if len(accumulated_outputs) != 1 else ''}"
                                + (" and reviewer assessment" if reviewer_output_data else "") + "…"
                            ),
                        },
                    )

                    synthesis_context = accumulated_outputs.copy()
                    if reviewer_output_data:
                        synthesis_context.append({
                            "task_id": "review",
                            "title": "Reviewer Assessment",
                            "summary": str(reviewer_output_data.get("summary", ""))[:600],
                            "findings": (reviewer_output_data.get("findings") or [])[:6],
                            "recommendations": (reviewer_output_data.get("recommendations") or [])[:4],
                            "risks": (reviewer_output_data.get("risks") or [])[:3],
                            "confidence": reviewer_output_data.get("confidence"),
                            "model": "reviewer",
                        })

                    synthesis_task = Task(
                        project_id=run.project_id,
                        run_id=run.id,
                        title="Synthesize final answer",
                        objective=(
                            f"Synthesize all worker task outputs"
                            + (" and the reviewer's assessment" if reviewer_output_data else "")
                            + f" into a clear, complete final answer for the user's original request:\n\n"
                            f"{run.user_request}\n\n"
                            "Your 'summary' field IS the final answer shown to the user — be comprehensive "
                            "and directly address the user's request. "
                            "Use 'findings' for key conclusions, 'recommendations' for actionable next steps, "
                            "and 'risks' for important caveats. "
                            "Do NOT just repeat individual worker outputs — synthesize them into a coherent whole."
                        ),
                        status="running",
                        priority="high",
                        input_context={"previous_task_outputs": synthesis_context},
                        acceptance_criteria=["Provide complete synthesized answer to user's request"],
                    )
                    db.add(synthesis_task)
                    await db.flush()

                    synthesis_emitter = _make_emitter(
                        db, run.project_id, run.id, str(supervisor.id), synthesis_task.id
                    )
                    synthesis_result = await agent_runner.execute_task(
                        task=synthesis_task,
                        agent=supervisor,
                        db=db,
                        official_decisions=decisions,
                        project_goal=project.goal or run.user_request,
                        run_id=run.id,
                        on_event=synthesis_emitter,
                    )
                    synthesis_task.status = "approved"
                    synthesis_output = synthesis_result["output"]

                    run.final_output = synthesis_output
                    await db.flush()

                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="synthesis.completed",
                        actor_type="agent", actor_id=str(supervisor.id),
                        payload={
                            "agent_name": supervisor.name,
                            "summary": str(synthesis_output.get("summary", ""))[:800],
                            "findings": (synthesis_output.get("findings") or [])[:6],
                            "recommendations": (synthesis_output.get("recommendations") or [])[:4],
                            "confidence": synthesis_output.get("confidence"),
                            "message": f"{supervisor.name} completed final synthesis",
                        },
                        task_id=synthesis_task.id,
                    )
                    await db.flush()

                except Exception as exc:
                    logger.error("Synthesis phase failed (non-fatal): %s", exc)

            # ── Phase: Completed ─────────────────────────────────────────────
            completed_count = len([t for t, _ in tasks if t.status == "output_ready"])
            failed_count = len([t for t, _ in tasks if t.status in ("rejected", "failed")])

            run.status = "completed"
            run.current_phase = "completed"
            run.completed_at = datetime.now(timezone.utc)
            await db.flush()

            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="run.completed",
                actor_type="service", actor_id="orchestrator",
                payload={
                    "completed_tasks": completed_count,
                    "failed_tasks": failed_count,
                    "total_tasks": len(tasks),
                    "has_final_output": run.final_output is not None,
                    "run_id": str(run_id),
                    "message": (
                        f"Run complete — {completed_count}/{len(tasks)} tasks succeeded"
                        + (f", {failed_count} failed" if failed_count else "")
                        + (" · final answer synthesized" if run.final_output else "")
                    ),
                },
            )
            await close_run_stream(str(run_id))
            await db.commit()

        except Exception as exc:
            logger.exception("Run %s failed with unhandled exception: %s", run_id, exc)
            run.status = "failed"
            run.error_message = str(exc)[:2048]
            run.completed_at = datetime.now(timezone.utc)
            await db.flush()

            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="run.failed",
                actor_type="service", actor_id="orchestrator",
                payload={"error": str(exc)[:512], "message": f"Run failed: {str(exc)[:200]}"},
            )
            await close_run_stream(str(run_id))
            await db.commit()


async def _select_agent(db, project_id: uuid.UUID, suggested_role: str = "worker"):
    """Select best agent for a task based on suggested authority level."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models.agent import Agent

    result = await db.execute(
        select(Agent).where(
            Agent.project_id == project_id,
            Agent.authority_level == suggested_role,
            Agent.is_active.is_(True),
        ).options(selectinload(Agent.model)).limit(1)
    )
    agent = result.scalar_one_or_none()
    if not agent:
        result = await db.execute(
            select(Agent).where(
                Agent.project_id == project_id,
                Agent.is_active.is_(True),
                Agent.authority_level != "super",
            ).options(selectinload(Agent.model)).limit(1)
        )
        agent = result.scalar_one_or_none()
    return agent
