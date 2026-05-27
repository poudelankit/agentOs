"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  X, Play, Pause, Square, Zap, CheckCircle2, XCircle,
  Clock, AlertTriangle, ChevronDown, ChevronRight,
  Loader2, Terminal, MessageSquare, Bot, User,
} from "lucide-react";
import { runs, hitl, type RunEvent, type Task, type HitlRequest, createRunStream } from "@/lib/api";
import { cn, statusColor, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

interface RunConsoleProps {
  runId: string;
  onClose: () => void;
}

const EVENT_ICONS: Record<string, React.ReactNode> = {
  "run.created": <Play className="h-3.5 w-3.5 text-blue-500" />,
  "run.planning_started": <Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin" />,
  "run.plan_ready": <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "task.started": <Bot className="h-3.5 w-3.5 text-blue-500" />,
  "task.output_ready": <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "task.failed": <XCircle className="h-3.5 w-3.5 text-red-500" />,
  "hitl.requested": <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />,
  "hitl.resolved": <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "run.completed": <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "run.failed": <XCircle className="h-3.5 w-3.5 text-red-500" />,
  "run.paused_by_human": <Pause className="h-3.5 w-3.5 text-amber-500" />,
  "run.interrupted": <AlertTriangle className="h-3.5 w-3.5 text-orange-500" />,
};

function eventLabel(type: string): string {
  return type
    .replace(/\./g, " › ")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function taskStatusIcon(status: string) {
  switch (status) {
    case "running":     return <Loader2 className="h-4 w-4 text-blue-500 animate-spin" />;
    case "output_ready":
    case "approved":    return <CheckCircle2 className="h-4 w-4 text-green-500" />;
    case "failed":
    case "rejected":    return <XCircle className="h-4 w-4 text-red-500" />;
    case "under_review":return <Clock className="h-4 w-4 text-purple-500" />;
    default:            return <Clock className="h-4 w-4 text-gray-400" />;
  }
}

export function RunConsole({ runId, onClose }: RunConsoleProps) {
  const qc = useQueryClient();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [isStreaming, setIsStreaming] = useState(true);
  const [expandedEvents, setExpandedEvents] = useState<Set<string>>(new Set());
  const [interruptMsg, setInterruptMsg] = useState("");
  const [showInterrupt, setShowInterrupt] = useState(false);
  const lastSeqRef = useRef(0);

  const { data: run } = useQuery({
    queryKey: ["run", runId],
    queryFn: () => runs.get(runId),
    refetchInterval: isStreaming ? false : 5_000,
  });

  const { data: tasks } = useQuery({
    queryKey: ["run-tasks", runId],
    queryFn: () => runs.tasks(runId),
    refetchInterval: 10_000,
  });

  const { data: pendingHitl } = useQuery({
    queryKey: ["run-hitl", runId],
    queryFn: () => hitl.list(undefined, "pending"),
    refetchInterval: 15_000,
    select: (data) => data.filter((h) => h.run_id === runId),
  });

  // Load historical events first
  useEffect(() => {
    runs.events(runId, 0).then((historical) => {
      if (historical.length) {
        setEvents(historical);
        lastSeqRef.current = historical[historical.length - 1].sequence;
      }
    }).catch(() => {});
  }, [runId]);

  // Subscribe to live SSE stream
  useEffect(() => {
    if (!isStreaming) return;

    const unsub = createRunStream(
      runId,
      (eventType, data) => {
        if (eventType === "run.completed" || eventType === "run.failed") {
          setIsStreaming(false);
          qc.invalidateQueries({ queryKey: ["run", runId] });
          qc.invalidateQueries({ queryKey: ["run-tasks", runId] });
        }
        const evt = data as RunEvent;
        if (evt?.id) {
          setEvents((prev) => {
            if (prev.some((e) => e.id === evt.id)) return prev;
            return [...prev, evt];
          });
          lastSeqRef.current = evt.sequence ?? lastSeqRef.current;
        }
      },
      lastSeqRef.current
    );

    return unsub;
  }, [runId, isStreaming, qc]);

  // Auto-scroll to bottom
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events]);

  const pauseRun = useMutation({
    mutationFn: () => runs.pause(runId),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["run", runId] }); toast.success("Run paused"); },
    onError: () => toast.error("Failed to pause"),
  });

  const resumeRun = useMutation({
    mutationFn: () => runs.resume(runId),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["run", runId] }); toast.success("Run resumed"); },
    onError: () => toast.error("Failed to resume"),
  });

  const cancelRun = useMutation({
    mutationFn: () => runs.cancel(runId),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["run", runId] }); toast.success("Run cancelled"); },
    onError: () => toast.error("Failed to cancel"),
  });

  const sendInterrupt = useMutation({
    mutationFn: () => runs.interrupt(runId, { message: interruptMsg }),
    onSuccess: () => { setInterruptMsg(""); setShowInterrupt(false); toast.success("Interrupt sent"); },
    onError: () => toast.error("Failed to send interrupt"),
  });

  const approveHitl = useMutation({
    mutationFn: (id: string) => hitl.approve(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["run-hitl", runId] }); toast.success("Approved"); },
  });

  const rejectHitl = useMutation({
    mutationFn: (id: string) => hitl.reject(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["run-hitl", runId] }); toast.success("Rejected"); },
  });

  const toggleExpand = useCallback((id: string) => {
    setExpandedEvents((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }, []);

  // Statuses where the run is actively executing (can be paused or cancelled)
  const ACTIVE_STATUSES = [
    "created", "planning", "plan_review", "task_assignment",
    "agent_execution", "review", "decision_pending", "approved", "memory_commit",
  ];
  const PAUSABLE_STATUSES = ["planning", "agent_execution", "review"];

  const isTerminal = run?.status
    ? ["completed", "failed", "cancelled", "archived", "interrupted"].includes(run.status)
    : false;

  const isActive = run?.status ? ACTIVE_STATUSES.includes(run.status) : false;
  const isPausable = run?.status ? PAUSABLE_STATUSES.includes(run.status) : false;
  const isPaused = run?.status === "paused_by_human";
  const isFailed = run?.status === "failed" || run?.status === "interrupted";
  const hasCancelableStatus = isActive || isPaused;

  // Check if any task has failed while run is still active
  const hasFailedTasks = tasks?.some((t) => t.status === "failed" || t.status === "rejected");

  return (
    <div className="bg-white border rounded-2xl shadow-lg overflow-hidden">
      {/* Console header */}
      <div className="flex items-center justify-between px-5 py-3 bg-gray-900 text-white">
        <div className="flex items-center gap-3">
          <Terminal className="h-4 w-4 text-green-400" />
          <div>
            <p className="text-sm font-medium line-clamp-1">{run?.user_request ?? "Loading…"}</p>
            <div className="flex items-center gap-2 mt-0.5">
              {run?.status && (
                <span className={cn("text-xs px-1.5 py-0.5 rounded font-medium", statusColor(run.status))}>
                  {run.status.replace(/_/g, " ")}
                </span>
              )}
              {run?.current_phase && (
                <span className="text-xs text-gray-400">Phase: {run.current_phase}</span>
              )}
              {isStreaming && isActive && (
                <span className="flex items-center gap-1 text-xs text-green-400">
                  <span className="h-1.5 w-1.5 rounded-full bg-green-400 animate-pulse" />
                  Live
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {/* Pause / Resume */}
          {isPausable && (
            <button
              onClick={() => pauseRun.mutate()}
              disabled={pauseRun.isPending}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded text-sm hover:bg-white/10 text-gray-300 hover:text-white transition"
              title="Pause run"
            >
              <Pause className="h-3.5 w-3.5" />
              <span className="text-xs">Pause</span>
            </button>
          )}
          {isPaused && (
            <button
              onClick={() => resumeRun.mutate()}
              disabled={resumeRun.isPending}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded text-sm hover:bg-white/10 text-green-400 hover:text-green-300 transition"
              title="Resume run"
            >
              <Play className="h-3.5 w-3.5" />
              <span className="text-xs">Resume</span>
            </button>
          )}

          {/* Interrupt */}
          {(isActive || isPaused) && (
            <button
              onClick={() => setShowInterrupt(!showInterrupt)}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded text-sm hover:bg-white/10 text-amber-400 hover:text-amber-300 transition"
              title="Send interrupt message"
            >
              <Zap className="h-3.5 w-3.5" />
              <span className="text-xs">Interrupt</span>
            </button>
          )}

          {/* Stop — prominent red button, always visible when run is active/paused */}
          {hasCancelableStatus && (
            <button
              onClick={() => cancelRun.mutate()}
              disabled={cancelRun.isPending}
              className="flex items-center gap-1 px-3 py-1.5 rounded bg-red-600 hover:bg-red-700 text-white text-sm font-medium disabled:opacity-50 transition"
              title="Stop and cancel this run"
            >
              <Square className="h-3.5 w-3.5" />
              <span className="text-xs">{cancelRun.isPending ? "Stopping…" : "Stop"}</span>
            </button>
          )}

          <button
            onClick={onClose}
            className="p-1.5 rounded hover:bg-white/10 text-gray-400 hover:text-white transition"
            title="Close console"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* ── Failure banner — shown when run has failed/interrupted ── */}
      {isFailed && (
        <div className="bg-red-950 border-b border-red-800 px-5 py-3 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2">
            <XCircle className="h-4 w-4 text-red-400 mt-0.5 shrink-0" />
            <div>
              <p className="text-sm font-semibold text-red-300">
                Run {run?.status === "interrupted" ? "interrupted" : "failed"}
              </p>
              <p className="text-xs text-red-400 mt-0.5">
                The run stopped. Review the events above to see what went wrong.
                You can start a new run from the project page.
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="shrink-0 px-3 py-1 rounded border border-red-700 text-red-300 text-xs hover:bg-red-900 transition"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* ── Warning banner — task failed but run is still active ── */}
      {isActive && hasFailedTasks && (
        <div className="bg-orange-950 border-b border-orange-800 px-5 py-3 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 text-orange-400 mt-0.5 shrink-0" />
            <p className="text-sm text-orange-300">
              One or more tasks failed. The run is still active.
              You can stop it now or let it continue.
            </p>
          </div>
          <button
            onClick={() => cancelRun.mutate()}
            disabled={cancelRun.isPending}
            className="shrink-0 flex items-center gap-1 px-3 py-1 rounded bg-red-600 hover:bg-red-700 text-white text-xs font-medium disabled:opacity-50 transition"
          >
            <Square className="h-3 w-3" />
            Stop now
          </button>
        </div>
      )}

      {/* Interrupt input */}
      {showInterrupt && (
        <div className="bg-amber-50 border-b border-amber-200 px-5 py-3 flex gap-3">
          <MessageSquare className="h-4 w-4 text-amber-600 mt-2 shrink-0" />
          <input
            className="flex-1 border border-amber-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-amber-400"
            placeholder="Send a context update to the run (e.g. 'Focus on mobile-first approach')…"
            value={interruptMsg}
            onChange={(e) => setInterruptMsg(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && interruptMsg && sendInterrupt.mutate()}
            autoFocus
          />
          <button
            onClick={() => sendInterrupt.mutate()}
            disabled={!interruptMsg || sendInterrupt.isPending}
            className="px-4 py-2 bg-amber-600 text-white rounded-lg text-sm hover:bg-amber-700 disabled:opacity-50 transition"
          >
            Send
          </button>
          <button
            onClick={() => setShowInterrupt(false)}
            className="px-3 py-2 text-sm text-gray-500 hover:text-gray-700"
          >
            Cancel
          </button>
        </div>
      )}

      {/* HITL pending approvals */}
      {(pendingHitl?.length ?? 0) > 0 && (
        <div className="border-b bg-amber-50 px-5 py-3">
          <p className="text-xs font-semibold text-amber-800 mb-2 flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5" />
            Waiting for your approval ({pendingHitl!.length})
          </p>
          <div className="space-y-2">
            {pendingHitl!.map((h) => (
              <div key={h.id} className="bg-white border border-amber-200 rounded-xl p-3 flex gap-3">
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium capitalize">{h.request_type.replace(/_/g, " ")}</p>
                  <p className="text-sm text-gray-600 mt-0.5 line-clamp-2">{h.prompt}</p>
                  <p className="text-xs text-gray-400 mt-1">
                    Expires {formatRelativeTime(h.expires_at)} · If no action: {h.timeout_action}
                  </p>
                </div>
                <div className="flex flex-col gap-1.5 shrink-0">
                  <button
                    onClick={() => approveHitl.mutate(h.id)}
                    disabled={approveHitl.isPending}
                    className="px-3 py-1.5 bg-green-600 text-white rounded-lg text-xs hover:bg-green-700 disabled:opacity-50 transition"
                  >
                    Approve
                  </button>
                  <button
                    onClick={() => rejectHitl.mutate(h.id)}
                    disabled={rejectHitl.isPending}
                    className="px-3 py-1.5 border border-red-200 text-red-600 rounded-lg text-xs hover:bg-red-50 disabled:opacity-50 transition"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="flex" style={{ height: "420px" }}>
        {/* Event timeline */}
        <div className="flex-1 overflow-y-auto px-5 py-4 font-mono text-xs">
          {events.length === 0 ? (
            <div className="flex items-center justify-center h-full text-gray-400">
              {isStreaming ? (
                <div className="flex items-center gap-2">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Waiting for events…
                </div>
              ) : (
                "No events"
              )}
            </div>
          ) : (
            events.map((evt) => {
              const isExpanded = expandedEvents.has(evt.id);
              const hasPayload = Object.keys(evt.payload).length > 0;

              return (
                <div key={evt.id} className="timeline-item mb-1.5">
                  <div
                    className={cn(
                      "flex items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-gray-50 cursor-pointer transition",
                      evt.event_type.includes("failed") && "bg-red-50 hover:bg-red-50"
                    )}
                    onClick={() => hasPayload && toggleExpand(evt.id)}
                  >
                    <span className="text-gray-400 shrink-0 mt-0.5 w-6 text-right">
                      {evt.sequence}
                    </span>
                    <span className="shrink-0 mt-0.5">
                      {EVENT_ICONS[evt.event_type] ?? <span className="h-3.5 w-3.5 rounded-full bg-gray-300 inline-block" />}
                    </span>
                    <div className="flex-1 min-w-0">
                      <span className={cn(
                        "font-semibold",
                        evt.event_type.includes("failed") ? "text-red-700" :
                        evt.event_type.includes("completed") ? "text-green-700" :
                        "text-gray-800"
                      )}>
                        {eventLabel(evt.event_type)}
                      </span>
                      {!!evt.payload?.message && (
                        <span className="text-gray-500 ml-2">{String(evt.payload.message)}</span>
                      )}
                      {!!evt.payload?.title && (
                        <span className="text-gray-500 ml-2">{String(evt.payload.title)}</span>
                      )}
                    </div>
                    <span className="text-gray-400 shrink-0">{formatRelativeTime(evt.created_at)}</span>
                    {hasPayload && (
                      <span className="text-gray-400 shrink-0">
                        {isExpanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                      </span>
                    )}
                  </div>
                  {isExpanded && hasPayload && (
                    <div className="ml-10 mr-2 mb-1">
                      <pre className="bg-gray-900 text-green-300 rounded-lg px-3 py-2 text-xs overflow-x-auto max-h-48">
                        {JSON.stringify(evt.payload, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              );
            })
          )}
          <div ref={bottomRef} />
        </div>

        {/* Task board sidebar */}
        {tasks && tasks.length > 0 && (
          <div className="w-72 border-l overflow-y-auto px-4 py-4 shrink-0">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
              Tasks ({tasks.length})
            </p>
            <div className="space-y-2">
              {tasks.map((task, i) => (
                <TaskCard key={task.id} task={task} index={i + 1} />
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="border-t px-5 py-2 flex items-center justify-between bg-gray-50">
        <p className="text-xs text-gray-400">
          {events.length} event{events.length !== 1 ? "s" : ""}
          {isStreaming && !isTerminal && " · streaming"}
        </p>
        {isTerminal && run?.completed_at && (
          <p className="text-xs text-gray-400">
            Completed {formatRelativeTime(run.completed_at)}
          </p>
        )}
      </div>
    </div>
  );
}

function TaskCard({ task, index }: { task: Task; index: number }) {
  return (
    <div className={cn(
      "rounded-xl border px-3 py-2.5 text-xs transition",
      task.status === "running" ? "border-blue-200 bg-blue-50" :
      task.status === "approved" || task.status === "output_ready" ? "border-green-200 bg-green-50" :
      task.status === "failed" || task.status === "rejected" ? "border-red-200 bg-red-50" :
      "border-gray-200 bg-white"
    )}>
      <div className="flex items-start gap-2 mb-1">
        <span className="text-gray-400 font-mono shrink-0">{index}.</span>
        {taskStatusIcon(task.status)}
        <p className="font-medium text-gray-800 line-clamp-2 leading-tight">{task.title}</p>
      </div>
      <div className="flex items-center justify-between mt-1.5 pl-8">
        <span className={cn("px-1.5 py-0.5 rounded font-medium", statusColor(task.status))}>
          {task.status.replace(/_/g, " ")}
        </span>
        <span className="text-gray-400">{task.priority}</span>
      </div>
    </div>
  );
}
