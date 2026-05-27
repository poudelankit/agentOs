"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  X, Play, Pause, Square, Zap, CheckCircle2, XCircle,
  Clock, AlertTriangle, ChevronDown, ChevronRight,
  Loader2, Terminal, MessageSquare, Bot,
  Brain, Cpu, ListChecks, BarChart2, AlertCircle,
  FileText, Lightbulb, ShieldAlert, Info,
} from "lucide-react";
import {
  runs, hitl,
  type RunEvent, type Task, type TaskOutput,
  createRunStream,
} from "@/lib/api";
import { cn, statusColor, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

interface RunConsoleProps {
  runId: string;
  onClose: () => void;
}

// ── Event registry ────────────────────────────────────────────────────────────

const EVENT_ICONS: Record<string, React.ReactNode> = {
  "run.created":         <Play className="h-3.5 w-3.5 text-blue-500" />,
  "run.phase_changed":   <Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin" />,
  "run.planning_started":<Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin" />,
  "run.plan_ready":      <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "plan.created":        <ListChecks className="h-3.5 w-3.5 text-blue-500" />,
  "agent.working":       <Brain className="h-3.5 w-3.5 text-violet-500 animate-pulse" />,
  "task.started":        <Bot className="h-3.5 w-3.5 text-blue-500" />,
  "task.output_ready":   <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "task.failed":         <XCircle className="h-3.5 w-3.5 text-red-500" />,
  "hitl.requested":      <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />,
  "hitl.resolved":       <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "human_interrupt.received": <MessageSquare className="h-3.5 w-3.5 text-amber-500" />,
  "run.completed":       <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "run.failed":          <XCircle className="h-3.5 w-3.5 text-red-500" />,
  "run.paused":          <Pause className="h-3.5 w-3.5 text-amber-500" />,
  "run.paused_by_human": <Pause className="h-3.5 w-3.5 text-amber-500" />,
  "run.interrupted":     <AlertTriangle className="h-3.5 w-3.5 text-orange-500" />,
  "run.cancelled":       <Square className="h-3.5 w-3.5 text-gray-400" />,
};

function eventLabel(type: string): string {
  return type
    .replace(/\./g, " › ")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function taskStatusIcon(status: string) {
  switch (status) {
    case "running":      return <Loader2 className="h-4 w-4 text-blue-500 animate-spin" />;
    case "output_ready":
    case "approved":     return <CheckCircle2 className="h-4 w-4 text-green-500" />;
    case "failed":
    case "rejected":     return <XCircle className="h-4 w-4 text-red-500" />;
    case "under_review": return <Clock className="h-4 w-4 text-purple-500" />;
    default:             return <Clock className="h-4 w-4 text-gray-400" />;
  }
}

// Confidence bar (0–1)
function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color = pct >= 75 ? "bg-green-500" : pct >= 50 ? "bg-amber-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-1.5">
      <div className="flex-1 h-1.5 bg-gray-200 rounded-full overflow-hidden">
        <div className={cn("h-full rounded-full", color)} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-[10px] text-gray-500 w-6 text-right">{pct}%</span>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function RunConsole({ runId, onClose }: RunConsoleProps) {
  const qc = useQueryClient();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [isStreaming, setIsStreaming] = useState(true);
  const [expandedEvents, setExpandedEvents] = useState<Set<string>>(new Set());
  const [expandedTasks, setExpandedTasks] = useState<Set<string>>(new Set());
  const [interruptMsg, setInterruptMsg] = useState("");
  const [showInterrupt, setShowInterrupt] = useState(false);
  const [activeTab, setActiveTab] = useState<"timeline" | "results">("timeline");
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

  const { data: outputs } = useQuery({
    queryKey: ["run-outputs", runId],
    queryFn: () => runs.outputs(runId),
    refetchInterval: 8_000,
  });

  // Map outputs by task_id for O(1) lookup
  const outputsByTask = useCallback((): Record<string, TaskOutput> => {
    if (!outputs) return {};
    return outputs.reduce<Record<string, TaskOutput>>((acc, o) => {
      acc[o.task_id] = o;
      return acc;
    }, {});
  }, [outputs]);

  const { data: pendingHitl } = useQuery({
    queryKey: ["run-hitl", runId],
    queryFn: () => hitl.list(undefined, "pending"),
    refetchInterval: 15_000,
    select: (data) => data.filter((h) => h.run_id === runId),
  });

  // Load historical events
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
          qc.invalidateQueries({ queryKey: ["run-outputs", runId] });
        }
        if (eventType === "task.output_ready") {
          qc.invalidateQueries({ queryKey: ["run-outputs", runId] });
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

  // Auto-scroll to bottom (only in timeline tab)
  useEffect(() => {
    if (activeTab === "timeline") bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events, activeTab]);

  const pauseRun  = useMutation({ mutationFn: () => runs.pause(runId),  onSuccess: () => { qc.invalidateQueries({ queryKey: ["run", runId] }); toast.success("Run paused");    }, onError: () => toast.error("Failed to pause") });
  const resumeRun = useMutation({ mutationFn: () => runs.resume(runId), onSuccess: () => { qc.invalidateQueries({ queryKey: ["run", runId] }); toast.success("Run resumed");   }, onError: () => toast.error("Failed to resume") });
  const cancelRun = useMutation({ mutationFn: () => runs.cancel(runId), onSuccess: () => { qc.invalidateQueries({ queryKey: ["run", runId] }); toast.success("Run cancelled"); }, onError: () => toast.error("Failed to cancel") });

  const sendInterrupt = useMutation({
    mutationFn: () => runs.interrupt(runId, { message: interruptMsg }),
    onSuccess: () => { setInterruptMsg(""); setShowInterrupt(false); toast.success("Interrupt sent"); },
    onError: () => toast.error("Failed to send interrupt"),
  });

  const approveHitl = useMutation({ mutationFn: (id: string) => hitl.approve(id), onSuccess: () => { qc.invalidateQueries({ queryKey: ["run-hitl", runId] }); toast.success("Approved"); } });
  const rejectHitl  = useMutation({ mutationFn: (id: string) => hitl.reject(id),  onSuccess: () => { qc.invalidateQueries({ queryKey: ["run-hitl", runId] }); toast.success("Rejected"); } });

  const toggleEvent = useCallback((id: string) => {
    setExpandedEvents((prev) => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  }, []);
  const toggleTask = useCallback((id: string) => {
    setExpandedTasks((prev) => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  }, []);

  const ACTIVE_STATUSES   = ["created","planning","plan_review","task_assignment","agent_execution","review","decision_pending","approved","memory_commit"];
  const PAUSABLE_STATUSES = ["planning","agent_execution","review"];
  const isTerminal   = run?.status ? ["completed","failed","cancelled","archived","interrupted"].includes(run.status) : false;
  const isActive     = run?.status ? ACTIVE_STATUSES.includes(run.status) : false;
  const isPausable   = run?.status ? PAUSABLE_STATUSES.includes(run.status) : false;
  const isPaused     = run?.status === "paused_by_human";
  const isFailed     = run?.status === "failed" || run?.status === "interrupted";
  const hasCancelableStatus = isActive || isPaused;
  const hasFailedTasks = tasks?.some((t) => t.status === "failed" || t.status === "rejected");

  const outMap = outputsByTask();
  const completedOutputs = outputs?.filter((o) => o.output !== null) ?? [];

  // Active agent (last task that is "running")
  const activeTask = tasks?.find((t) => t.status === "running");

  return (
    <div className="bg-white border rounded-2xl shadow-lg overflow-hidden">

      {/* ── Header ────────────────────────────────────────────────────────────── */}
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
          {isPausable && (
            <button onClick={() => pauseRun.mutate()} disabled={pauseRun.isPending}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded text-sm hover:bg-white/10 text-gray-300 hover:text-white transition">
              <Pause className="h-3.5 w-3.5" /><span className="text-xs">Pause</span>
            </button>
          )}
          {isPaused && (
            <button onClick={() => resumeRun.mutate()} disabled={resumeRun.isPending}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded text-sm hover:bg-white/10 text-green-400 hover:text-green-300 transition">
              <Play className="h-3.5 w-3.5" /><span className="text-xs">Resume</span>
            </button>
          )}
          {(isActive || isPaused) && (
            <button onClick={() => setShowInterrupt(!showInterrupt)}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded text-sm hover:bg-white/10 text-amber-400 hover:text-amber-300 transition">
              <Zap className="h-3.5 w-3.5" /><span className="text-xs">Interrupt</span>
            </button>
          )}
          {hasCancelableStatus && (
            <button onClick={() => cancelRun.mutate()} disabled={cancelRun.isPending}
              className="flex items-center gap-1 px-3 py-1.5 rounded bg-red-600 hover:bg-red-700 text-white text-sm font-medium disabled:opacity-50 transition">
              <Square className="h-3.5 w-3.5" />
              <span className="text-xs">{cancelRun.isPending ? "Stopping…" : "Stop"}</span>
            </button>
          )}
          <button onClick={onClose} className="p-1.5 rounded hover:bg-white/10 text-gray-400 hover:text-white transition">
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* ── Active agent banner ────────────────────────────────────────────────── */}
      {isActive && activeTask && (
        <div className="bg-violet-950 border-b border-violet-800 px-5 py-2 flex items-center gap-2">
          <Brain className="h-3.5 w-3.5 text-violet-400 animate-pulse shrink-0" />
          <p className="text-xs text-violet-300">
            Agent working on: <span className="font-semibold text-violet-200">{activeTask.title}</span>
          </p>
        </div>
      )}

      {/* ── Failure banner ─────────────────────────────────────────────────────── */}
      {isFailed && (
        <div className="bg-red-950 border-b border-red-800 px-5 py-3 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2">
            <XCircle className="h-4 w-4 text-red-400 mt-0.5 shrink-0" />
            <div>
              <p className="text-sm font-semibold text-red-300">Run {run?.status === "interrupted" ? "interrupted" : "failed"}</p>
              <p className="text-xs text-red-400 mt-0.5">Review the events above to see what went wrong.</p>
            </div>
          </div>
          <button onClick={onClose} className="shrink-0 px-3 py-1 rounded border border-red-700 text-red-300 text-xs hover:bg-red-900 transition">
            Dismiss
          </button>
        </div>
      )}

      {/* ── Warning: task failed while run active ─────────────────────────────── */}
      {isActive && hasFailedTasks && (
        <div className="bg-orange-950 border-b border-orange-800 px-5 py-3 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 text-orange-400 mt-0.5 shrink-0" />
            <p className="text-sm text-orange-300">One or more tasks failed. The run is still active.</p>
          </div>
          <button onClick={() => cancelRun.mutate()} disabled={cancelRun.isPending}
            className="shrink-0 flex items-center gap-1 px-3 py-1 rounded bg-red-600 hover:bg-red-700 text-white text-xs font-medium disabled:opacity-50 transition">
            <Square className="h-3 w-3" /> Stop now
          </button>
        </div>
      )}

      {/* ── Interrupt input ─────────────────────────────────────────────────────── */}
      {showInterrupt && (
        <div className="bg-amber-50 border-b border-amber-200 px-5 py-3 flex gap-3">
          <MessageSquare className="h-4 w-4 text-amber-600 mt-2 shrink-0" />
          <input
            className="flex-1 border border-amber-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-amber-400"
            placeholder="Send context update (e.g. 'Focus on mobile-first approach')…"
            value={interruptMsg}
            onChange={(e) => setInterruptMsg(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && interruptMsg && sendInterrupt.mutate()}
            autoFocus
          />
          <button onClick={() => sendInterrupt.mutate()} disabled={!interruptMsg || sendInterrupt.isPending}
            className="px-4 py-2 bg-amber-600 text-white rounded-lg text-sm hover:bg-amber-700 disabled:opacity-50 transition">
            Send
          </button>
          <button onClick={() => setShowInterrupt(false)} className="px-3 py-2 text-sm text-gray-500 hover:text-gray-700">
            Cancel
          </button>
        </div>
      )}

      {/* ── HITL pending approvals ─────────────────────────────────────────────── */}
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
                  <p className="text-xs text-gray-400 mt-1">Expires {formatRelativeTime(h.expires_at)} · If no action: {h.timeout_action}</p>
                </div>
                <div className="flex flex-col gap-1.5 shrink-0">
                  <button onClick={() => approveHitl.mutate(h.id)} disabled={approveHitl.isPending}
                    className="px-3 py-1.5 bg-green-600 text-white rounded-lg text-xs hover:bg-green-700 disabled:opacity-50 transition">Approve</button>
                  <button onClick={() => rejectHitl.mutate(h.id)} disabled={rejectHitl.isPending}
                    className="px-3 py-1.5 border border-red-200 text-red-600 rounded-lg text-xs hover:bg-red-50 disabled:opacity-50 transition">Reject</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Tab bar ─────────────────────────────────────────────────────────────── */}
      <div className="flex border-b bg-gray-50">
        {(["timeline", "results"] as const).map((tab) => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            className={cn(
              "flex items-center gap-1.5 px-5 py-2.5 text-xs font-medium border-b-2 transition",
              activeTab === tab
                ? "border-blue-500 text-blue-600 bg-white"
                : "border-transparent text-gray-500 hover:text-gray-700 hover:bg-gray-100"
            )}
          >
            {tab === "timeline" ? <Terminal className="h-3.5 w-3.5" /> : <ListChecks className="h-3.5 w-3.5" />}
            {tab === "timeline" ? "Event Timeline" : `Results${completedOutputs.length > 0 ? ` (${completedOutputs.length})` : ""}`}
          </button>
        ))}
      </div>

      {/* ── Body ─────────────────────────────────────────────────────────────────── */}
      <div className="flex" style={{ height: "420px" }}>

        {/* ── Timeline tab ──────────────────────────────────────────────────────── */}
        {activeTab === "timeline" && (
          <>
            <div className="flex-1 overflow-y-auto px-5 py-4 font-mono text-xs">
              {events.length === 0 ? (
                <div className="flex items-center justify-center h-full text-gray-400">
                  {isStreaming
                    ? <div className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />Waiting for events…</div>
                    : "No events"}
                </div>
              ) : (
                events.map((evt) => {
                  const isExpanded = expandedEvents.has(evt.id);
                  const hasPayload = Object.keys(evt.payload).length > 0;
                  const isAgentWorking = evt.event_type === "agent.working";

                  return (
                    <div key={evt.id} className="timeline-item mb-1.5">
                      <div
                        className={cn(
                          "flex items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-gray-50 cursor-pointer transition",
                          evt.event_type.includes("failed")    && "bg-red-50 hover:bg-red-50",
                          isAgentWorking                       && "bg-violet-50 hover:bg-violet-50",
                          evt.event_type === "task.output_ready" && "bg-green-50 hover:bg-green-50",
                        )}
                        onClick={() => hasPayload && toggleEvent(evt.id)}
                      >
                        <span className="text-gray-400 shrink-0 mt-0.5 w-6 text-right">{evt.sequence}</span>
                        <span className="shrink-0 mt-0.5">
                          {EVENT_ICONS[evt.event_type] ?? <span className="h-3.5 w-3.5 rounded-full bg-gray-300 inline-block" />}
                        </span>
                        <div className="flex-1 min-w-0">
                          <span className={cn(
                            "font-semibold",
                            evt.event_type.includes("failed")      ? "text-red-700" :
                            evt.event_type.includes("completed")   ? "text-green-700" :
                            isAgentWorking                         ? "text-violet-700" :
                            evt.event_type === "task.output_ready" ? "text-green-700" :
                            "text-gray-800"
                          )}>
                            {eventLabel(evt.event_type)}
                          </span>
                          {/* Inline summary for key events */}
                          {evt.event_type === "agent.working" && !!evt.payload?.message && (
                            <span className="text-violet-600 ml-2 italic">{String(evt.payload.message)}</span>
                          )}
                          {evt.event_type === "task.output_ready" && !!evt.payload?.summary && (
                            <span className="text-green-700 ml-2">{String(evt.payload.summary)}</span>
                          )}
                          {evt.event_type === "task.started" && !!evt.payload?.agent_name && (
                            <span className="text-blue-600 ml-2">
                              {String(evt.payload.agent_name)}
                              {!!evt.payload?.model && <span className="text-gray-400 ml-1">({String(evt.payload.model)})</span>}
                            </span>
                          )}
                          {evt.event_type === "plan.created" && !!evt.payload?.task_titles && (
                            <span className="text-blue-600 ml-2">
                              {(evt.payload.task_titles as string[]).slice(0, 3).join(", ")}
                              {(evt.payload.task_titles as string[]).length > 3 && ` +${(evt.payload.task_titles as string[]).length - 3} more`}
                            </span>
                          )}
                          {!["agent.working","task.output_ready","task.started","plan.created"].includes(evt.event_type) && !!evt.payload?.message && (
                            <span className="text-gray-500 ml-2">{String(evt.payload.message)}</span>
                          )}
                          {!["agent.working","task.output_ready","task.started","plan.created"].includes(evt.event_type) && !evt.payload?.message && !!evt.payload?.title && (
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
                    <TaskCard
                      key={task.id}
                      task={task}
                      index={i + 1}
                      output={outMap[task.id] ?? null}
                      expanded={expandedTasks.has(task.id)}
                      onToggle={() => toggleTask(task.id)}
                    />
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {/* ── Results tab ─────────────────────────────────────────────────────────── */}
        {activeTab === "results" && (
          <div className="flex-1 overflow-y-auto px-5 py-4">
            {!outputs || outputs.length === 0 ? (
              <div className="flex items-center justify-center h-full text-gray-400 text-sm">
                {isActive
                  ? <div className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />Waiting for task results…</div>
                  : "No task results available"}
              </div>
            ) : (
              <div className="space-y-4">
                {outputs.map((out, i) => (
                  <TaskResultCard key={out.task_id} output={out} index={i + 1} />
                ))}
              </div>
            )}
          </div>
        )}

      </div>

      {/* ── Footer ─────────────────────────────────────────────────────────────── */}
      <div className="border-t px-5 py-2 flex items-center justify-between bg-gray-50">
        <p className="text-xs text-gray-400">
          {events.length} event{events.length !== 1 ? "s" : ""}
          {isStreaming && isActive && " · streaming"}
          {tasks && tasks.length > 0 && ` · ${tasks.length} tasks`}
        </p>
        {isTerminal && run?.completed_at && (
          <p className="text-xs text-gray-400">Completed {formatRelativeTime(run.completed_at)}</p>
        )}
      </div>
    </div>
  );
}

// ── TaskCard (sidebar) ────────────────────────────────────────────────────────

interface TaskCardProps {
  task: Task;
  index: number;
  output: TaskOutput | null;
  expanded: boolean;
  onToggle: () => void;
}

function TaskCard({ task, index, output, expanded, onToggle }: TaskCardProps) {
  const hasOutput = output?.output !== null;
  return (
    <div className={cn(
      "rounded-xl border text-xs transition",
      task.status === "running"                               ? "border-blue-200 bg-blue-50" :
      task.status === "approved" || task.status === "output_ready" ? "border-green-200 bg-green-50" :
      task.status === "failed"   || task.status === "rejected"    ? "border-red-200 bg-red-50" :
      "border-gray-200 bg-white"
    )}>
      {/* Header row */}
      <div
        className={cn("flex items-start gap-2 px-3 py-2.5 cursor-pointer", hasOutput && "hover:opacity-90")}
        onClick={() => hasOutput && onToggle()}
      >
        <span className="text-gray-400 font-mono shrink-0">{index}.</span>
        {taskStatusIcon(task.status)}
        <div className="flex-1 min-w-0">
          <p className="font-medium text-gray-800 line-clamp-2 leading-tight">{task.title}</p>
          {task.status === "running" && (
            <p className="text-violet-500 mt-0.5 flex items-center gap-1">
              <Brain className="h-3 w-3 animate-pulse" /> Agent working…
            </p>
          )}
          {hasOutput && output?.confidence !== null && output?.confidence !== undefined && (
            <div className="mt-1.5">
              <ConfidenceBar value={output.confidence} />
            </div>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <span className={cn("px-1.5 py-0.5 rounded font-medium", statusColor(task.status))}>
            {task.status.replace(/_/g, " ")}
          </span>
          {hasOutput && (
            expanded ? <ChevronDown className="h-3 w-3 text-gray-400" /> : <ChevronRight className="h-3 w-3 text-gray-400" />
          )}
        </div>
      </div>

      {/* Expanded output preview */}
      {expanded && hasOutput && output?.output && (
        <div className="border-t px-3 py-2 space-y-1.5 bg-white/60">
          {output.output.summary && (
            <p className="text-gray-700 leading-relaxed line-clamp-4">{String(output.output.summary)}</p>
          )}
          {output.model_name_used && (
            <p className="text-gray-400 flex items-center gap-1">
              <Cpu className="h-3 w-3" />{output.model_name_used}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

// ── TaskResultCard (results tab) ──────────────────────────────────────────────

function TaskResultCard({ output, index }: { output: TaskOutput; index: number }) {
  const [expanded, setExpanded] = useState(false);
  const hasResult = output.output !== null;
  const out = output.output;

  return (
    <div className={cn(
      "border rounded-xl overflow-hidden",
      output.task_status === "output_ready" || output.task_status === "approved"
        ? "border-green-200"
        : output.task_status === "failed" || output.task_status === "rejected"
        ? "border-red-200"
        : "border-gray-200"
    )}>
      {/* Card header */}
      <div
        className={cn(
          "flex items-start gap-3 px-4 py-3 cursor-pointer",
          output.task_status === "output_ready" || output.task_status === "approved" ? "bg-green-50" :
          output.task_status === "failed" || output.task_status === "rejected" ? "bg-red-50" :
          "bg-gray-50"
        )}
        onClick={() => hasResult && setExpanded(!expanded)}
      >
        <span className="text-gray-400 text-xs font-mono mt-0.5 shrink-0">{index}.</span>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-gray-900">{output.task_title}</p>
          <p className="text-xs text-gray-500 mt-0.5 line-clamp-1">{output.task_objective}</p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {output.confidence !== null && output.confidence !== undefined && (
            <div className="flex items-center gap-1">
              <BarChart2 className="h-3.5 w-3.5 text-gray-400" />
              <span className="text-xs text-gray-500">{Math.round(output.confidence * 100)}%</span>
            </div>
          )}
          <span className={cn("text-xs px-1.5 py-0.5 rounded font-medium", statusColor(output.task_status))}>
            {output.task_status.replace(/_/g, " ")}
          </span>
          {hasResult && (expanded ? <ChevronDown className="h-4 w-4 text-gray-400" /> : <ChevronRight className="h-4 w-4 text-gray-400" />)}
        </div>
      </div>

      {/* No output yet */}
      {!hasResult && (
        <div className="px-4 py-3 text-xs text-gray-400 flex items-center gap-1.5">
          {output.task_status === "running"
            ? <><Loader2 className="h-3.5 w-3.5 animate-spin" />Agent is processing this task…</>
            : output.task_status === "pending" || output.task_status === "assigned"
            ? <><Clock className="h-3.5 w-3.5" />Waiting to be processed…</>
            : <><AlertCircle className="h-3.5 w-3.5" />No output recorded</>
          }
        </div>
      )}

      {/* Expanded result */}
      {expanded && hasResult && out && (
        <div className="bg-white px-4 py-3 space-y-3 text-sm">

          {/* Summary */}
          {out.summary && (
            <section>
              <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1 flex items-center gap-1">
                <FileText className="h-3.5 w-3.5" /> Summary
              </h4>
              <p className="text-gray-700 leading-relaxed">{String(out.summary)}</p>
            </section>
          )}

          {/* Confidence bar */}
          {output.confidence !== null && output.confidence !== undefined && (
            <section>
              <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1 flex items-center gap-1">
                <BarChart2 className="h-3.5 w-3.5" /> Confidence
              </h4>
              <ConfidenceBar value={output.confidence} />
            </section>
          )}

          {/* Findings */}
          {Array.isArray(out.findings) && out.findings.length > 0 && (
            <section>
              <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1 flex items-center gap-1">
                <Lightbulb className="h-3.5 w-3.5" /> Findings
              </h4>
              <ul className="space-y-1">
                {(out.findings as string[]).map((f, i) => (
                  <li key={i} className="flex items-start gap-1.5 text-gray-700">
                    <span className="text-blue-400 shrink-0 mt-0.5">›</span>{f}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Recommendations */}
          {Array.isArray(out.recommendations) && out.recommendations.length > 0 && (
            <section>
              <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1 flex items-center gap-1">
                <CheckCircle2 className="h-3.5 w-3.5" /> Recommendations
              </h4>
              <ul className="space-y-1">
                {(out.recommendations as string[]).map((r, i) => (
                  <li key={i} className="flex items-start gap-1.5 text-gray-700">
                    <span className="text-green-500 shrink-0 mt-0.5">✓</span>{r}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Risks */}
          {Array.isArray(out.risks) && out.risks.length > 0 && (
            <section>
              <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1 flex items-center gap-1">
                <ShieldAlert className="h-3.5 w-3.5" /> Risks
              </h4>
              <ul className="space-y-1">
                {(out.risks as string[]).map((r, i) => (
                  <li key={i} className="flex items-start gap-1.5 text-gray-700">
                    <span className="text-red-400 shrink-0 mt-0.5">⚠</span>{r}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Deviation flags */}
          {output.deviation_flags?.length > 0 && (
            <section>
              <h4 className="text-xs font-semibold text-amber-600 uppercase tracking-wide mb-1 flex items-center gap-1">
                <AlertTriangle className="h-3.5 w-3.5" /> Deviation Flags
              </h4>
              <ul className="space-y-1">
                {output.deviation_flags.map((f, i) => (
                  <li key={i} className="text-amber-700 flex items-start gap-1.5">
                    <span className="shrink-0">!</span>{f}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Needs review / clarification badges */}
          {(out.needs_review || out.needs_clarification) && (
            <div className="flex gap-2">
              {out.needs_review && (
                <span className="flex items-center gap-1 text-xs bg-amber-100 text-amber-700 px-2 py-1 rounded-full">
                  <Info className="h-3 w-3" /> Needs review
                </span>
              )}
              {out.needs_clarification && (
                <span className="flex items-center gap-1 text-xs bg-blue-100 text-blue-700 px-2 py-1 rounded-full">
                  <MessageSquare className="h-3 w-3" /> Needs clarification
                </span>
              )}
            </div>
          )}

          {/* Model used + timestamp */}
          <div className="flex items-center gap-3 pt-1 border-t text-xs text-gray-400">
            {output.model_name_used && (
              <span className="flex items-center gap-1"><Cpu className="h-3 w-3" />{output.model_name_used}</span>
            )}
            {output.output_created_at && (
              <span>{formatRelativeTime(output.output_created_at)}</span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
