"""
Run Worker — executes a complete project run through all phases.
Follows the main orchestrator flow defined in the blueprint.
"""
from __future__ import annotations

import asyncio
import json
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

            # Find the supervisor agent — eagerly load .model to avoid lazy-load
            # errors when the relationship is accessed inside the async context.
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

            # Create a planning task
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

            # ── Execute planning with supervisor ─────────────────────────────
            plan_result = await agent_runner.execute_task(
                task=planning_task,
                agent=supervisor,
                db=db,
                official_decisions=decisions,
                project_goal=project.goal or run.user_request,
                run_id=run.id,
            )
            planning_task.status = "approved"

            plan_data = plan_result["output"]
            task_plans = plan_data.get("tasks", plan_data.get("findings", []))

            # If supervisor returned text-only summary, create a default single task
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

            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="plan.created",
                actor_type="agent", actor_id=str(supervisor.id),
                payload={
                    "task_count": len(task_plans),
                    "task_titles": [
                        str(tp.get("title", tp) if isinstance(tp, dict) else tp)[:80]
                        for tp in task_plans[:10]
                    ],
                    "agent_name": supervisor.name,
                },
            )
            await broadcast(str(run_id), "plan.created", {"task_count": len(task_plans), "agent_name": supervisor.name})

            # ── Phase: Task Assignment ────────────────────────────────────────
            run.status = "task_assignment"
            run.current_phase = "task_assignment"
            await db.flush()

            # Create tasks from plan
            tasks = []
            for i, tp in enumerate(task_plans[:20]):  # Max 20 tasks
                if isinstance(tp, str):
                    tp = {"title": tp, "objective": tp}

                # Find best agent for this task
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
                tasks.append(task)

            await db.flush()
            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="task.created",
                actor_type="service", actor_id="orchestrator",
                payload={"task_ids": [str(t.id) for t in tasks]},
            )

            # ── Phase: Agent Execution ────────────────────────────────────────
            run.status = "agent_execution"
            run.current_phase = "agent_execution"
            await db.flush()
            await broadcast(str(run_id), "run.phase_changed", {"phase": "agent_execution"})

            for task in tasks:
                # Check for pause/cancel
                await db.refresh(run)
                if run.status in ("paused_by_human", "cancelled"):
                    logger.info("Run %s paused/cancelled during execution", run_id)
                    return

                if not task.assigned_agent_id:
                    task.status = "rejected"
                    task.completed_at = datetime.now(timezone.utc)
                    continue

                agent_res = await db.execute(
                    select(Agent).where(Agent.id == task.assigned_agent_id)
                    .options(selectinload(Agent.model))
                )
                agent = agent_res.scalar_one_or_none()
                if not agent:
                    task.status = "rejected"
                    continue

                task.status = "running"
                await db.flush()

                # Resolve model name for richer event payloads
                from app.models.model import Model as ModelOrm
                model_res = await db.execute(
                    select(ModelOrm).where(ModelOrm.id == agent.model_id)
                )
                _model_orm = model_res.scalar_one_or_none()
                _model_name = _model_orm.model_name if _model_orm else "unknown"

                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="task.started",
                    actor_type="agent", actor_id=str(agent.id),
                    payload={
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "agent_name": agent.name,
                        "agent_role": agent.role,
                        "model": _model_name,
                    },
                    task_id=task.id,
                )
                await broadcast(
                    str(run_id), "task.started",
                    {"task_id": str(task.id), "task_title": task.title, "agent_name": agent.name, "model": _model_name}
                )

                # Emit a "working" heartbeat so the UI can show the agent is actively processing
                await append_event(
                    db=db, project_id=run.project_id, run_id=run.id,
                    event_type="agent.working",
                    actor_type="agent", actor_id=str(agent.id),
                    payload={
                        "task_id": str(task.id),
                        "task_title": task.title,
                        "agent_name": agent.name,
                        "message": f"{agent.name} ({_model_name}) is processing: {task.title}",
                    },
                    task_id=task.id,
                )
                await broadcast(
                    str(run_id), "agent.working",
                    {"task_id": str(task.id), "agent_name": agent.name, "message": f"Processing: {task.title}"}
                )

                try:
                    output = await agent_runner.execute_task(
                        task=task,
                        agent=agent,
                        db=db,
                        official_decisions=decisions,
                        project_goal=project.goal or run.user_request,
                        run_id=run.id,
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
                        },
                        task_id=task.id,
                    )
                    await broadcast(
                        str(run_id), "task.output_ready",
                        {
                            "task_id": str(task.id),
                            "output_id": output["output_id"],
                            "summary": str(out_data.get("summary", ""))[:200],
                            "confidence": out_data.get("confidence"),
                        }
                    )

                except Exception as exc:
                    logger.error("Task %s failed: %s", task.id, exc)
                    task.status = "rejected"
                    task.completed_at = datetime.now(timezone.utc)
                    await append_event(
                        db=db, project_id=run.project_id, run_id=run.id,
                        event_type="task.failed",
                        actor_type="service", actor_id="orchestrator",
                        payload={"task_id": str(task.id), "error": str(exc)},
                        task_id=task.id,
                    )

                await db.flush()

            # ── Phase: Completed ─────────────────────────────────────────────
            run.status = "completed"
            run.current_phase = "completed"
            run.completed_at = datetime.now(timezone.utc)
            await db.flush()

            completed_count = len([t for t in tasks if t.status == "output_ready"])
            failed_count = len([t for t in tasks if t.status in ("rejected", "failed")])
            await append_event(
                db=db, project_id=run.project_id, run_id=run.id,
                event_type="run.completed",
                actor_type="service", actor_id="orchestrator",
                payload={
                    "completed_tasks": completed_count,
                    "failed_tasks": failed_count,
                    "total_tasks": len(tasks),
                    "message": f"Run complete — {completed_count}/{len(tasks)} tasks succeeded",
                },
            )
            await broadcast(str(run_id), "run.completed", {"run_id": str(run_id)})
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
                payload={"error": str(exc)[:512]},
            )
            await broadcast(str(run_id), "run.failed", {"error": str(exc)[:256]})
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
        # Fallback: any active agent
        result = await db.execute(
            select(Agent).where(
                Agent.project_id == project_id,
                Agent.is_active.is_(True),
                Agent.authority_level != "super",  # Reserve supervisor for planning
            ).options(selectinload(Agent.model)).limit(1)
        )
        agent = result.scalar_one_or_none()
    return agent
