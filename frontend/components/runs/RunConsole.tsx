"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  X, Play, Pause, Square, Zap, CheckCircle2, XCircle,
  Clock, AlertTriangle, ChevronDown, ChevronRight,
  Loader2, Terminal, MessageSquare,
  Brain, Cpu, ListChecks, BarChart2, AlertCircle,
  FileText, Lightbulb, ShieldAlert, Info, Bot,
  User, ArrowRight, Workflow, Sparkles, Shield,
  Download, Copy, Check,
} from "lucide-react";
import {
  runs, hitl, artifacts as artifactsApi,
  type RunEvent, type Task, type TaskOutput, type RunArtifact,
  createRunStream,
} from "@/lib/api";
import { cn, statusColor, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

interface RunConsoleProps {
  runId: string;
  onClose: () => void;
}

// ── Event icons for timeline tab ──────────────────────────────────────────────

const EVENT_ICONS: Record<string, React.ReactNode> = {
  "run.created":              <Play className="h-3.5 w-3.5 text-blue-500" />,
  "run.phase_changed":        <Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin" />,
  "run.planning_started":     <Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin" />,
  "plan.created":             <ListChecks className="h-3.5 w-3.5 text-blue-500" />,
  "supervisor.planning":      <Brain className="h-3.5 w-3.5 text-purple-500 animate-pulse" />,
  "supervisor.plan_ready":    <ListChecks className="h-3.5 w-3.5 text-purple-500" />,
  "task.assigned":            <ArrowRight className="h-3.5 w-3.5 text-gray-500" />,
  "agent.prompt_sent":        <Bot className="h-3.5 w-3.5 text-blue-400" />,
  "agent.response_received":  <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "agent.working":            <Brain className="h-3.5 w-3.5 text-violet-500 animate-pulse" />,
  "task.started":             <Bot className="h-3.5 w-3.5 text-blue-500" />,
  "task.output_ready":        <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "task.failed":              <XCircle className="h-3.5 w-3.5 text-red-500" />,
  "hitl.requested":           <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />,
  "hitl.resolved":            <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "human_interrupt.received": <MessageSquare className="h-3.5 w-3.5 text-amber-500" />,
  "review.started":           <Shield className="h-3.5 w-3.5 text-amber-500 animate-pulse" />,
  "review.completed":         <Shield className="h-3.5 w-3.5 text-amber-500" />,
  "synthesis.started":        <Sparkles className="h-3.5 w-3.5 text-purple-500 animate-pulse" />,
  "synthesis.completed":      <Sparkles className="h-3.5 w-3.5 text-purple-500" />,
  "sandbox.running":          <Terminal className="h-3.5 w-3.5 text-cyan-400 animate-pulse" />,
  "sandbox.success":          <CheckCircle2 className="h-3.5 w-3.5 text-green-400" />,
  "sandbox.error":            <XCircle className="h-3.5 w-3.5 text-red-400" />,
  "sandbox.debug":            <Zap className="h-3.5 w-3.5 text-amber-400 animate-pulse" />,
  "run.completed":            <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />,
  "run.failed":               <XCircle className="h-3.5 w-3.5 text-red-500" />,
  "run.paused":               <Pause className="h-3.5 w-3.5 text-amber-500" />,
  "run.paused_by_human":      <Pause className="h-3.5 w-3.5 text-amber-500" />,
  "run.interrupted":          <AlertTriangle className="h-3.5 w-3.5 text-orange-500" />,
  "run.cancelled":            <Square className="h-3.5 w-3.5 text-gray-400" />,
};

function eventLabel(type: string): string {
  return type.replace(/\./g, " › ").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function taskStatusIcon(status: string) {
  switch (status) {
    case "running":       return <Loader2 className="h-4 w-4 text-blue-500 animate-spin" />;
    case "output_ready":
    case "approved":      return <CheckCircle2 className="h-4 w-4 text-green-500" />;
    case "failed":
    case "rejected":      return <XCircle className="h-4 w-4 text-red-500" />;
    case "under_review":  return <Clock className="h-4 w-4 text-purple-500" />;
    default:              return <Clock className="h-4 w-4 text-gray-400" />;
  }
}

function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color = pct >= 75 ? "bg-green-500" : pct >= 50 ? "bg-amber-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-1.5">
      <div className="flex-1 h-1.5 bg-gray-200 rounded-full overflow-hidden">
        <div className={cn("h-full rounded-full", color)} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-[10px] text-gray-500 w-7 text-right">{pct}%</span>
    </div>
  );
}

// ── Conversation helpers ───────────────────────────────────────────────────────

/** Which events appear in the Conversation tab */
const CONVO_EVENTS = new Set([
  "run.created",
  "supervisor.planning",
  "agent.prompt_sent",
  "supervisor.plan_ready",
  "task.assigned",
  "task.started",
  "agent.response_received",
  "task.output_ready",
  "task.failed",
  "sandbox.running",
  "sandbox.success",
  "sandbox.error",
  "sandbox.debug",
  "review.started",
  "review.completed",
  "synthesis.started",
  "synthesis.completed",
  "run.completed",
  "run.failed",
  "run.cancelled",
  "human_interrupt.received",
]);

type AgentRole = "super" | "worker" | "reviewer" | "system" | "user";

function roleFromEvent(evt: RunEvent): AgentRole {
  if (evt.event_type === "run.created") return "user";
  if (evt.event_type.startsWith("supervisor") || evt.event_type.startsWith("synthesis")) return "super";
  if (evt.event_type.startsWith("review")) return "reviewer";
  if (evt.actor_type === "service" || evt.actor_id === "orchestrator") return "system";
  const role = (evt.payload?.agent_role as string | undefined) ?? "";
  if (role === "super") return "super";
  if (role === "reviewer") return "reviewer";
  return "worker";
}

const ROLE_STYLES: Record<AgentRole, { bubble: string; label: string; icon: React.ReactNode; dot: string }> = {
  user:     { bubble: "bg-blue-600 text-white ml-auto",              label: "You",       icon: <User className="h-4 w-4" />,   dot: "bg-blue-600" },
  super:    { bubble: "bg-purple-50 border border-purple-200 text-purple-900", label: "Supervisor", icon: <Brain className="h-4 w-4 text-purple-600" />, dot: "bg-purple-500" },
  worker:   { bubble: "bg-blue-50  border border-blue-200  text-blue-900",   label: "Worker",     icon: <Bot className="h-4 w-4 text-blue-600" />,    dot: "bg-blue-500" },
  reviewer: { bubble: "bg-amber-50 border border-amber-200 text-amber-900",  label: "Reviewer",   icon: <ShieldAlert className="h-4 w-4 text-amber-600" />, dot: "bg-amber-500" },
  system:   { bubble: "bg-gray-100 border border-gray-200  text-gray-700",   label: "System",     icon: <Workflow className="h-4 w-4 text-gray-500" />, dot: "bg-gray-400" },
};

// ── Main component ─────────────────────────────────────────────────────────────

export function RunConsole({ runId, onClose }: RunConsoleProps) {
  const qc = useQueryClient();
  const bottomRef = useRef<HTMLDivElement>(null);
  const convoBottomRef = useRef<HTMLDivElement>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [isStreaming, setIsStreaming] = useState(true);
  const [expandedEvents, setExpandedEvents] = useState<Set<string>>(new Set());
  const [expandedTasks, setExpandedTasks] = useState<Set<string>>(new Set());
  const [interruptMsg, setInterruptMsg] = useState("");
  const [showInterrupt, setShowInterrupt] = useState(false);
  const [activeTab, setActiveTab] = useState<"conversation" | "timeline" | "results">("conversation");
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

  const outputsByTask = useCallback((): Record<string, TaskOutput> => {
    if (!outputs) return {};
    return outputs.reduce<Record<string, TaskOutput>>((acc, o) => { acc[o.task_id] = o; return acc; }, {});
  }, [outputs]);

  const { data: runArtifacts } = useQuery({
    queryKey: ["run-artifacts", runId],
    queryFn: () => artifactsApi.list(runId),
    refetchInterval: 10_000,
  });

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

  // Subscribe to live SSE
  useEffect(() => {
    if (!isStreaming) return;
    const unsub = createRunStream(runId, (eventType, data) => {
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
    }, lastSeqRef.current);
    return unsub;
  }, [runId, isStreaming, qc]);

  // Auto-scroll
  useEffect(() => {
    if (activeTab === "timeline")      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    if (activeTab === "conversation")  convoBottomRef.current?.scrollIntoView({ behavior: "smooth" });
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

  const toggleEvent = useCallback((id: string) => { setExpandedEvents((p) => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n; }); }, []);
  const toggleTask  = useCallback((id: string) => { setExpandedTasks ((p) => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n; }); }, []);

  const ACTIVE_STATUSES   = ["created","planning","plan_review","task_assignment","agent_execution","review","decision_pending","approved","memory_commit"];
  const PAUSABLE_STATUSES = ["planning","agent_execution","review"];
  const isTerminal  = run?.status ? ["completed","failed","cancelled","archived","interrupted"].includes(run.status) : false;
  const isActive    = run?.status ? ACTIVE_STATUSES.includes(run.status) : false;
  const isPausable  = run?.status ? PAUSABLE_STATUSES.includes(run.status) : false;
  const isPaused    = run?.status === "paused_by_human";
  const isFailed    = run?.status === "failed" || run?.status === "interrupted";
  const hasCancelableStatus = isActive || isPaused;
  const hasFailedTasks = tasks?.some((t) => t.status === "failed" || t.status === "rejected");

  const outMap = outputsByTask();
  const completedOutputs = outputs?.filter((o) => o.output !== null) ?? [];
  const activeTask = tasks?.find((t) => t.status === "running");
  const convoEvents = events.filter((e) => CONVO_EVENTS.has(e.event_type));

  return (
    <div className="bg-white border rounded-2xl shadow-lg overflow-hidden">

      {/* ── Header ──────────────────────────────────────────────────────────── */}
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
              {run?.current_phase && <span className="text-xs text-gray-400">Phase: {run.current_phase}</span>}
              {isStreaming && isActive && (
                <span className="flex items-center gap-1 text-xs text-green-400">
                  <span className="h-1.5 w-1.5 rounded-full bg-green-400 animate-pulse" /> Live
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

      {/* ── Active agent banner ─────────────────────────────────────────────── */}
      {isActive && activeTask && (
        <div className="bg-violet-950 border-b border-violet-800 px-5 py-2 flex items-center gap-2">
          <Brain className="h-3.5 w-3.5 text-violet-400 animate-pulse shrink-0" />
          <p className="text-xs text-violet-300">
            Agent working on: <span className="font-semibold text-violet-200">{activeTask.title}</span>
          </p>
        </div>
      )}

      {/* ── Failure banner ──────────────────────────────────────────────────── */}
      {isFailed && (
        <div className="bg-red-950 border-b border-red-800 px-5 py-3 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2">
            <XCircle className="h-4 w-4 text-red-400 mt-0.5 shrink-0" />
            <div>
              <p className="text-sm font-semibold text-red-300">Run {run?.status === "interrupted" ? "interrupted" : "failed"}</p>
              <p className="text-xs text-red-400 mt-0.5">Review the conversation or timeline to see what went wrong.</p>
            </div>
          </div>
          <button onClick={onClose} className="shrink-0 px-3 py-1 rounded border border-red-700 text-red-300 text-xs hover:bg-red-900 transition">Dismiss</button>
        </div>
      )}

      {/* ── Task-failed warning ─────────────────────────────────────────────── */}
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

      {/* ── Interrupt input ─────────────────────────────────────────────────── */}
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
            className="px-4 py-2 bg-amber-600 text-white rounded-lg text-sm hover:bg-amber-700 disabled:opacity-50 transition">Send</button>
          <button onClick={() => setShowInterrupt(false)} className="px-3 py-2 text-sm text-gray-500 hover:text-gray-700">Cancel</button>
        </div>
      )}

      {/* ── HITL pending ────────────────────────────────────────────────────── */}
      {(pendingHitl?.length ?? 0) > 0 && (
        <div className="border-b bg-amber-50 px-5 py-3">
          <p className="text-xs font-semibold text-amber-800 mb-2 flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5" /> Waiting for your approval ({pendingHitl!.length})
          </p>
          <div className="space-y-2">
            {pendingHitl!.map((h) => (
              <div key={h.id} className="bg-white border border-amber-200 rounded-xl p-3 flex gap-3">
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium capitalize">{h.request_type.replace(/_/g, " ")}</p>
                  <p className="text-sm text-gray-600 mt-0.5 line-clamp-2">{h.prompt}</p>
                  <p className="text-xs text-gray-400 mt-1">Expires {formatRelativeTime(h.expires_at)} · {h.timeout_action}</p>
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

      {/* ── Tab bar ─────────────────────────────────────────────────────────── */}
      <div className="flex border-b bg-gray-50">
        {(["conversation", "timeline", "results"] as const).map((tab) => (
          <button key={tab} onClick={() => setActiveTab(tab)}
            className={cn(
              "flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 transition",
              activeTab === tab
                ? "border-blue-500 text-blue-600 bg-white"
                : "border-transparent text-gray-500 hover:text-gray-700 hover:bg-gray-100"
            )}>
            {tab === "conversation" && <Workflow className="h-3.5 w-3.5" />}
            {tab === "timeline"     && <Terminal className="h-3.5 w-3.5" />}
            {tab === "results"      && <ListChecks className="h-3.5 w-3.5" />}
            {tab === "conversation" ? "Conversation" : tab === "timeline" ? "Timeline" : `Results${completedOutputs.length > 0 ? ` (${completedOutputs.length})` : ""}`}
          </button>
        ))}
      </div>

      {/* ── Body ────────────────────────────────────────────────────────────── */}
      <div style={{ height: "480px" }} className="overflow-hidden">

        {/* ── CONVERSATION TAB ──────────────────────────────────────────────── */}
        {activeTab === "conversation" && (
          <div className="h-full overflow-y-auto px-4 py-4 space-y-3">
            {convoEvents.length === 0 ? (
              <div className="flex items-center justify-center h-full text-gray-400 text-sm">
                {isStreaming
                  ? <div className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />Waiting for agent activity…</div>
                  : "No conversation recorded"}
              </div>
            ) : (
              convoEvents.map((evt) => (
                <ConversationBubble
                  key={evt.id}
                  evt={evt}
                  expanded={expandedEvents.has(evt.id)}
                  onToggle={() => toggleEvent(evt.id)}
                  run={run}
                />
              ))
            )}
            {isActive && isStreaming && (
              <div className="flex items-center gap-2 text-xs text-gray-400 px-2">
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> Agents are working…
              </div>
            )}
            <div ref={convoBottomRef} />
          </div>
        )}

        {/* ── TIMELINE TAB ──────────────────────────────────────────────────── */}
        {activeTab === "timeline" && (
          <div className="flex h-full">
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
                  return (
                    <div key={evt.id} className="timeline-item mb-1.5">
                      <div
                        className={cn(
                          "flex items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-gray-50 cursor-pointer transition",
                          evt.event_type.includes("failed")    && "bg-red-50 hover:bg-red-50",
                          evt.event_type === "agent.working"   && "bg-violet-50 hover:bg-violet-50",
                          evt.event_type === "agent.prompt_sent" && "bg-blue-50 hover:bg-blue-50",
                          evt.event_type === "agent.response_received" && "bg-green-50 hover:bg-green-50",
                          evt.event_type === "supervisor.planning" && "bg-purple-50 hover:bg-purple-50",
                          evt.event_type === "supervisor.plan_ready" && "bg-purple-50 hover:bg-purple-50",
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
                            evt.event_type.includes("failed")        ? "text-red-700" :
                            evt.event_type.includes("completed")     ? "text-green-700" :
                            evt.event_type.startsWith("supervisor")  ? "text-purple-700" :
                            evt.event_type === "agent.response_received" ? "text-green-700" :
                            evt.event_type === "agent.prompt_sent"   ? "text-blue-700" :
                            "text-gray-800"
                          )}>
                            {eventLabel(evt.event_type)}
                          </span>
                          {!!evt.payload?.message && (
                            <span className="text-gray-500 ml-2">{String(evt.payload.message)}</span>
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

            {/* Task sidebar */}
            {tasks && tasks.length > 0 && (
              <div className="w-64 border-l overflow-y-auto px-3 py-4 shrink-0">
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">Tasks ({tasks.length})</p>
                <div className="space-y-2">
                  {tasks.map((task, i) => (
                    <TaskCard key={task.id} task={task} index={i + 1} output={outMap[task.id] ?? null} expanded={expandedTasks.has(task.id)} onToggle={() => toggleTask(task.id)} />
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* ── RESULTS TAB ───────────────────────────────────────────────────── */}
        {activeTab === "results" && (
          <div className="h-full overflow-y-auto px-5 py-4">
            {/* Final Answer card — shown when supervisor synthesis is complete */}
            {run?.final_output && (
              <FinalAnswerCard finalOutput={run.final_output} run={run} outputs={outputs ?? []} />
            )}

            {!outputs || outputs.length === 0 ? (
              !run?.final_output && (
                <div className="flex items-center justify-center h-full text-gray-400 text-sm">
                  {isActive
                    ? <div className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />Waiting for task results…</div>
                    : "No task results available"}
                </div>
              )
            ) : (
              <div className="space-y-4 mt-4">
                {outputs.map((out, i) => <TaskResultCard key={out.task_id} output={out} index={i + 1} />)}
              </div>
            )}

            {/* ── HTML Preview (auto-rendered for HTML artifacts) ────────── */}
            {runArtifacts && runArtifacts.some(isHtmlArtifact) && (
              <HtmlPreviewSection artifacts={runArtifacts} />
            )}

            {/* ── Artifacts (files produced by agents) ──────────────────── */}
            {runArtifacts && runArtifacts.length > 0 && (
              <ArtifactsPanel artifacts={runArtifacts} runId={runId} />
            )}
          </div>
        )}
      </div>

      {/* ── Footer ──────────────────────────────────────────────────────────── */}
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

// ── ConversationBubble ────────────────────────────────────────────────────────

interface BubbleProps {
  evt: RunEvent;
  expanded: boolean;
  onToggle: () => void;
  run?: import("@/lib/api").Run | null;
}

function ConversationBubble({ evt, expanded, onToggle, run }: BubbleProps) {
  const role = roleFromEvent(evt);
  const style = ROLE_STYLES[role];
  const p = evt.payload;

  // ── System divider (task.assigned, run.completed, run.failed, etc.) ──────
  if (role === "system" || evt.event_type === "task.assigned") {
    return (
      <div className="flex items-center gap-2 my-1">
        <div className="flex-1 border-t border-gray-200" />
        <div className="flex items-center gap-1.5 shrink-0 bg-gray-100 border border-gray-200 rounded-full px-3 py-1">
          {evt.event_type === "task.assigned" ? (
            <>
              <ArrowRight className="h-3 w-3 text-gray-500" />
              <span className="text-xs text-gray-600">
                <span className="font-semibold">{String(p?.task_title ?? "Task")}</span>
                {" → "}
                <span className="font-semibold text-blue-600">{String(p?.agent_name ?? "Agent")}</span>
                {p?.agent_role ? <span className="text-gray-400 ml-1">({String(p.agent_role)})</span> : null}
                {p?.priority ? <span className="ml-1 text-gray-400">· {String(p.priority)}</span> : null}
              </span>
            </>
          ) : evt.event_type === "run.completed" ? (
            <>
              <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />
              <span className="text-xs text-green-700 font-medium">{String(p?.message ?? "Run completed")}</span>
            </>
          ) : evt.event_type === "run.failed" ? (
            <>
              <XCircle className="h-3.5 w-3.5 text-red-500" />
              <span className="text-xs text-red-700 font-medium">{String(p?.message ?? "Run failed")}</span>
            </>
          ) : evt.event_type === "run.cancelled" ? (
            <>
              <Square className="h-3 w-3 text-gray-400" />
              <span className="text-xs text-gray-600">Run cancelled</span>
            </>
          ) : (
            <>
              {style.icon}
              <span className="text-xs text-gray-600">{String(p?.message ?? eventLabel(evt.event_type))}</span>
            </>
          )}
        </div>
        <div className="flex-1 border-t border-gray-200" />
      </div>
    );
  }

  // ── User request ─────────────────────────────────────────────────────────
  if (evt.event_type === "run.created") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[78%]">
          <div className="flex items-center justify-end gap-1.5 mb-1">
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
            <span className="text-xs font-semibold text-blue-600">You</span>
          </div>
          <div className="bg-blue-600 text-white rounded-2xl rounded-tr-sm px-4 py-3 text-sm">
            {run?.user_request ?? String(p?.user_request ?? "Request sent")}
          </div>
        </div>
      </div>
    );
  }

  // ── Human interrupt ───────────────────────────────────────────────────────
  if (evt.event_type === "human_interrupt.received") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[78%]">
          <div className="flex items-center justify-end gap-1.5 mb-1">
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
            <span className="text-xs font-semibold text-amber-600">You (interrupt)</span>
          </div>
          <div className="bg-amber-100 border border-amber-300 text-amber-900 rounded-2xl rounded-tr-sm px-4 py-3 text-sm">
            <span className="font-medium">⚡ Interrupt: </span>{String(p?.message ?? "")}
          </div>
        </div>
      </div>
    );
  }

  // ── Agent prompt_sent — collapsible prompt details ────────────────────────
  if (evt.event_type === "agent.prompt_sent") {
    const agentRole = String(p?.agent_role ?? "worker");
    const s = agentRole === "super" ? ROLE_STYLES.super : agentRole === "reviewer" ? ROLE_STYLES.reviewer : ROLE_STYLES.worker;
    return (
      <div className="flex gap-2.5">
        <div className={cn("h-7 w-7 rounded-full flex items-center justify-center shrink-0 mt-1", s.dot)}>
          {s.icon}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Agent")}</span>
            <span className="text-xs text-gray-400 bg-gray-100 px-1.5 py-0.5 rounded">{String(p?.model ?? "")}</span>
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <button
            onClick={onToggle}
            className={cn(
              "w-full text-left rounded-xl border px-3.5 py-2.5 text-sm transition",
              agentRole === "super"
                ? "bg-purple-50 border-purple-200 hover:bg-purple-100"
                : "bg-blue-50 border-blue-200 hover:bg-blue-100"
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className={cn("font-medium text-xs", agentRole === "super" ? "text-purple-700" : "text-blue-700")}>
                📤 Sending prompt to {String(p?.model ?? "model")} for &ldquo;{String(p?.task_title ?? "task")}&rdquo;
              </span>
              {expanded ? <ChevronDown className="h-3.5 w-3.5 text-gray-400 shrink-0" /> : <ChevronRight className="h-3.5 w-3.5 text-gray-400 shrink-0" />}
            </div>
            {expanded && (
              <div className="mt-2.5 space-y-2">
                {!!p?.system_prompt_preview && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mb-1">System prompt (preview)</p>
                    <pre className="bg-gray-900 text-purple-300 rounded-lg px-3 py-2 text-xs overflow-x-auto whitespace-pre-wrap break-words max-h-40">
                      {String(p.system_prompt_preview)}
                    </pre>
                  </div>
                )}
                {!!p?.user_message_preview && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mb-1">User message (preview)</p>
                    <pre className="bg-gray-900 text-green-300 rounded-lg px-3 py-2 text-xs overflow-x-auto whitespace-pre-wrap break-words max-h-40">
                      {String(p.user_message_preview)}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </button>
        </div>
      </div>
    );
  }

  // ── Supervisor planning ────────────────────────────────────────────────────
  if (evt.event_type === "supervisor.planning") {
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-purple-500 flex items-center justify-center shrink-0 mt-1">
          <Brain className="h-4 w-4 text-white" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Supervisor")}</span>
            <span className="text-xs text-purple-600 bg-purple-50 px-1.5 py-0.5 rounded border border-purple-200">supervisor</span>
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <div className="bg-purple-50 border border-purple-200 rounded-2xl rounded-tl-sm px-4 py-3 text-sm text-purple-900">
            <div className="flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin shrink-0" />
              <span>{String(p?.message ?? "Analyzing request…")}</span>
            </div>
            {!!p?.user_request && (
              <div className="mt-2 bg-purple-100 rounded-lg px-3 py-2 text-xs text-purple-700 border border-purple-200">
                <span className="font-semibold">Request: </span>{String(p.user_request)}
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  // ── Supervisor plan ready ──────────────────────────────────────────────────
  if (evt.event_type === "supervisor.plan_ready") {
    const taskList = (p?.tasks as Array<{ title?: string; priority?: string; suggested_role?: string; objective?: string }> | undefined) ?? [];
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-purple-500 flex items-center justify-center shrink-0 mt-1">
          <ListChecks className="h-4 w-4 text-white" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Supervisor")}</span>
            <span className="text-xs text-purple-600 bg-purple-50 px-1.5 py-0.5 rounded border border-purple-200">plan ready</span>
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <div className="bg-purple-50 border border-purple-200 rounded-2xl rounded-tl-sm px-4 py-3 text-sm">
            {!!p?.summary && (
              <p className="text-purple-900 mb-3">{String(p.summary)}</p>
            )}
            <p className="text-xs font-semibold text-purple-700 mb-2">
              Execution plan — {taskList.length} task{taskList.length !== 1 ? "s" : ""}:
            </p>
            <div className="space-y-2">
              {taskList.map((t, i) => (
                <div key={i} className="flex items-start gap-2 bg-white border border-purple-200 rounded-lg px-3 py-2">
                  <span className="text-purple-400 font-mono text-xs shrink-0 mt-0.5">{i + 1}.</span>
                  <div className="flex-1 min-w-0">
                    <p className="text-xs font-semibold text-gray-800">{t.title ?? "Untitled"}</p>
                    {t.objective && <p className="text-xs text-gray-500 mt-0.5 line-clamp-2">{t.objective}</p>}
                  </div>
                  <div className="flex flex-col items-end gap-1 shrink-0">
                    <span className={cn("text-xs px-1.5 py-0.5 rounded font-medium",
                      t.priority === "high" ? "bg-red-100 text-red-700" :
                      t.priority === "medium" ? "bg-amber-100 text-amber-700" :
                      "bg-gray-100 text-gray-600"
                    )}>{t.priority ?? "medium"}</span>
                    {t.suggested_role && (
                      <span className="text-xs text-purple-600">{t.suggested_role}</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // ── Agent response received ────────────────────────────────────────────────
  if (evt.event_type === "agent.response_received") {
    const agentRole = String(p?.agent_role ?? "worker");
    const s = agentRole === "super" ? ROLE_STYLES.super : agentRole === "reviewer" ? ROLE_STYLES.reviewer : ROLE_STYLES.worker;
    const findings = (p?.findings as string[] | undefined) ?? [];
    const recommendations = (p?.recommendations as string[] | undefined) ?? [];
    const risks = (p?.risks as string[] | undefined) ?? [];
    const deviations = (p?.deviation_flags as string[] | undefined) ?? [];
    const confidence = p?.confidence as number | undefined;

    return (
      <div className="flex gap-2.5">
        <div className={cn("h-7 w-7 rounded-full flex items-center justify-center shrink-0 mt-1", s.dot)}>
          {s.icon}
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Agent")}</span>
            <span className="text-xs text-gray-400 bg-gray-100 px-1.5 py-0.5 rounded">{String(p?.model ?? "")}</span>
            {confidence !== undefined && (
              <span className={cn("text-xs px-1.5 py-0.5 rounded font-medium",
                confidence >= 0.75 ? "bg-green-100 text-green-700" :
                confidence >= 0.50 ? "bg-amber-100 text-amber-700" :
                "bg-red-100 text-red-700"
              )}>{Math.round(confidence * 100)}% confidence</span>
            )}
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <button
            onClick={onToggle}
            className={cn(
              "w-full text-left rounded-2xl rounded-tl-sm border px-4 py-3 text-sm transition",
              agentRole === "super"
                ? "bg-purple-50 border-purple-200 hover:bg-purple-100"
                : agentRole === "reviewer"
                ? "bg-amber-50 border-amber-200 hover:bg-amber-100"
                : "bg-green-50 border-green-200 hover:bg-green-100"
            )}
          >
            {/* Task title */}
            <p className="text-xs font-semibold text-gray-500 mb-1.5">
              ✅ Completed: &ldquo;{String(p?.task_title ?? "task")}&rdquo;
            </p>

            {/* Summary */}
            {!!p?.summary && (
              <p className={cn("text-sm leading-relaxed", agentRole === "super" ? "text-purple-900" : "text-gray-800")}>
                {String(p.summary)}
              </p>
            )}

            {/* Token usage */}
            {(!!p?.token_input || !!p?.token_output) && (
              <p className="text-xs text-gray-400 mt-1.5 flex items-center gap-1">
                <Cpu className="h-3 w-3" />
                {Number(p.token_input ?? 0).toLocaleString()} in + {Number(p.token_output ?? 0).toLocaleString()} out tokens
                {!!p?.cost_estimate ? ` · $${Number(p.cost_estimate).toFixed(4)}` : ""}
              </p>
            )}

            {/* Expandable details */}
            {(findings.length > 0 || recommendations.length > 0 || risks.length > 0 || deviations.length > 0) && (
              <div className="mt-2 flex items-center gap-1 text-xs text-gray-400">
                {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                {expanded ? "Hide" : "Show"} details
                {findings.length > 0 && <span className="ml-1 bg-blue-100 text-blue-700 px-1.5 py-0.5 rounded">{findings.length} findings</span>}
                {recommendations.length > 0 && <span className="ml-1 bg-green-100 text-green-700 px-1.5 py-0.5 rounded">{recommendations.length} recs</span>}
                {risks.length > 0 && <span className="ml-1 bg-red-100 text-red-700 px-1.5 py-0.5 rounded">{risks.length} risks</span>}
              </div>
            )}

            {expanded && (
              <div className="mt-3 space-y-3 border-t border-gray-200 pt-3">
                {findings.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-blue-700 flex items-center gap-1 mb-1"><Lightbulb className="h-3.5 w-3.5" />Findings</p>
                    <ul className="space-y-1">{findings.map((f, i) => <li key={i} className="text-xs text-gray-700 flex gap-1.5"><span className="text-blue-400 shrink-0">›</span>{f}</li>)}</ul>
                  </div>
                )}
                {recommendations.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-green-700 flex items-center gap-1 mb-1"><CheckCircle2 className="h-3.5 w-3.5" />Recommendations</p>
                    <ul className="space-y-1">{recommendations.map((r, i) => <li key={i} className="text-xs text-gray-700 flex gap-1.5"><span className="text-green-500 shrink-0">✓</span>{r}</li>)}</ul>
                  </div>
                )}
                {risks.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-red-700 flex items-center gap-1 mb-1"><ShieldAlert className="h-3.5 w-3.5" />Risks</p>
                    <ul className="space-y-1">{risks.map((r, i) => <li key={i} className="text-xs text-gray-700 flex gap-1.5"><span className="text-red-400 shrink-0">⚠</span>{r}</li>)}</ul>
                  </div>
                )}
                {deviations.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-amber-700 flex items-center gap-1 mb-1"><AlertTriangle className="h-3.5 w-3.5" />Deviation flags</p>
                    <ul className="space-y-1">{deviations.map((d, i) => <li key={i} className="text-xs text-amber-800 flex gap-1.5"><span className="shrink-0">!</span>{d}</li>)}</ul>
                  </div>
                )}
                {(!!p?.needs_review || !!p?.needs_clarification) && (
                  <div className="flex gap-2">
                    {!!p?.needs_review && (
                      <span className="flex items-center gap-1 text-xs bg-amber-100 text-amber-700 px-2 py-1 rounded-full"><Info className="h-3 w-3" />Needs review</span>
                    )}
                    {!!p?.needs_clarification && (
                      <span className="flex items-center gap-1 text-xs bg-blue-100 text-blue-700 px-2 py-1 rounded-full"><MessageSquare className="h-3 w-3" />Needs clarification</span>
                    )}
                  </div>
                )}
              </div>
            )}
          </button>
        </div>
      </div>
    );
  }

  // ── task.output_ready confirmation ────────────────────────────────────────
  if (evt.event_type === "task.output_ready") {
    return (
      <div className="flex items-center gap-2 px-2">
        <CheckCircle2 className="h-4 w-4 text-green-500 shrink-0" />
        <p className="text-xs text-green-700">
          <span className="font-semibold">{String(p?.task_title ?? "Task")}</span>
          {" completed"}
          {p?.confidence !== undefined && p?.confidence !== null && (
            <span className="text-gray-400 ml-1">· {Math.round(Number(p.confidence) * 100)}% confidence</span>
          )}
        </p>
        <span className="text-xs text-gray-400 ml-auto">{formatRelativeTime(evt.created_at)}</span>
      </div>
    );
  }

  // ── task.failed ───────────────────────────────────────────────────────────
  if (evt.event_type === "task.failed") {
    return (
      <div className="flex items-start gap-2 px-2 py-1 bg-red-50 rounded-lg border border-red-200">
        <XCircle className="h-4 w-4 text-red-500 shrink-0 mt-0.5" />
        <div className="flex-1">
          <p className="text-xs text-red-700 font-semibold">Task failed: {String(p?.task_title ?? "")}</p>
          {!!p?.error && <p className="text-xs text-red-500 mt-0.5">{String(p.error)}</p>}
        </div>
        <span className="text-xs text-gray-400 shrink-0">{formatRelativeTime(evt.created_at)}</span>
      </div>
    );
  }

  // ── agent.tool_used ───────────────────────────────────────────────────────
  if (evt.event_type === "agent.tool_used") {
    const toolName  = (p.tool_name  as string) ?? "tool";
    const toolArgs  = p.tool_args   as Record<string, string> | undefined;
    const preview   = (p.result_preview as string) ?? "";
    const agentName = (p.agent_name as string) ?? "Agent";
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-yellow-100 border border-yellow-300 flex items-center justify-center shrink-0 mt-1">
          <Zap className="h-3.5 w-3.5 text-yellow-600" />
        </div>
        <div className="flex-1 min-w-0 bg-yellow-50 border border-yellow-200 rounded-xl px-3 py-2.5">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-yellow-700">{agentName}</span>
            <span className="text-xs text-yellow-600 bg-yellow-100 px-1.5 py-0.5 rounded font-mono">
              {toolName}()
            </span>
          </div>
          {toolArgs && Object.keys(toolArgs).length > 0 && (
            <div className="text-xs text-yellow-800 font-mono bg-yellow-100 rounded px-2 py-1 mb-1.5 truncate">
              {Object.entries(toolArgs).map(([k, v]) => `${k}: "${v}"`).join("  ·  ")}
            </div>
          )}
          {preview && (
            <p className="text-xs text-gray-600 line-clamp-2">{preview}</p>
          )}
          <span className="text-xs text-gray-400 mt-1 block">{formatRelativeTime(evt.created_at)}</span>
        </div>
      </div>
    );
  }

  // ── Sandbox events ────────────────────────────────────────────────────────
  if (evt.event_type.startsWith("sandbox.")) {
    const isRunning = evt.event_type === "sandbox.running";
    const isSuccess = evt.event_type === "sandbox.success";
    const isError   = evt.event_type === "sandbox.error";
    const isDebug   = evt.event_type === "sandbox.debug";
    const files = (p?.files as string[] | undefined) ?? [];
    const attempt = p?.attempt as number | undefined;

    return (
      <div className="flex items-center gap-2 my-1 pl-10">
        <div className={cn(
          "flex items-center gap-2 rounded-lg px-3 py-2 border text-xs font-mono w-full",
          isRunning ? "bg-cyan-950/30 border-cyan-700/40 text-cyan-300" :
          isSuccess ? "bg-green-950/30 border-green-700/40 text-green-300" :
          isError   ? "bg-red-950/30 border-red-700/40 text-red-300" :
          isDebug   ? "bg-amber-950/30 border-amber-700/40 text-amber-300" :
          "bg-gray-900 border-gray-700 text-gray-300"
        )}>
          <Terminal className="h-3.5 w-3.5 shrink-0" />
          <span className="flex-1">
            {isRunning && `⚙ Running in sandbox${attempt ? ` (attempt ${attempt})` : ""}${files.length ? `: ${files.join(", ")}` : ""}…`}
            {isSuccess && `✓ Sandbox passed${attempt ? ` (attempt ${attempt})` : ""}`}
            {isError   && `✗ Sandbox failed${attempt ? ` (attempt ${attempt})` : ""}: ${String(p?.output_preview ?? "").slice(0, 120)}`}
            {isDebug   && `🔧 Agent debugging error (attempt ${attempt ?? "?"})…`}
          </span>
          {(isRunning || isDebug) && <Loader2 className="h-3 w-3 animate-spin shrink-0" />}
        </div>
      </div>
    );
  }

  // ── review.started ────────────────────────────────────────────────────────
  if (evt.event_type === "review.started") {
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-amber-500 flex items-center justify-center shrink-0 mt-1">
          <Shield className="h-4 w-4 text-white" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Reviewer")}</span>
            <span className="text-xs text-amber-600 bg-amber-50 px-1.5 py-0.5 rounded border border-amber-200">reviewing</span>
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <div className="bg-amber-50 border border-amber-200 rounded-2xl rounded-tl-sm px-4 py-3 text-sm text-amber-900">
            <div className="flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 text-amber-500 animate-spin shrink-0" />
              <span>{String(p?.message ?? "Reviewing all task outputs…")}</span>
            </div>
            {!!p?.task_count && (
              <p className="text-xs text-amber-600 mt-1.5">
                Evaluating {String(p.task_count)} task output{Number(p.task_count) !== 1 ? "s" : ""} for completeness, accuracy, and consistency
              </p>
            )}
          </div>
        </div>
      </div>
    );
  }

  // ── review.completed ──────────────────────────────────────────────────────
  if (evt.event_type === "review.completed") {
    const deviations = (p?.deviation_flags as string[] | undefined) ?? [];
    const confidence = p?.confidence as number | undefined;
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-amber-500 flex items-center justify-center shrink-0 mt-1">
          <Shield className="h-4 w-4 text-white" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Reviewer")}</span>
            <span className="text-xs text-amber-600 bg-amber-50 px-1.5 py-0.5 rounded border border-amber-200">review complete</span>
            {confidence !== undefined && (
              <span className={cn("text-xs px-1.5 py-0.5 rounded font-medium",
                confidence >= 0.75 ? "bg-green-100 text-green-700" :
                confidence >= 0.50 ? "bg-amber-100 text-amber-700" :
                "bg-red-100 text-red-700"
              )}>{Math.round(confidence * 100)}% confidence</span>
            )}
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <button
            onClick={onToggle}
            className="w-full text-left bg-amber-50 border border-amber-200 hover:bg-amber-100 rounded-2xl rounded-tl-sm px-4 py-3 text-sm transition"
          >
            <p className="text-xs font-semibold text-gray-500 mb-1.5">🛡 Review assessment</p>
            {!!p?.summary && (
              <p className="text-amber-900 leading-relaxed">{String(p.summary)}</p>
            )}
            {deviations.length > 0 && (
              <div className="mt-2 flex items-center gap-1 text-xs text-amber-700">
                {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                {deviations.length} deviation flag{deviations.length !== 1 ? "s" : ""}
              </div>
            )}
            {expanded && deviations.length > 0 && (
              <div className="mt-2 border-t border-amber-200 pt-2 space-y-1">
                {deviations.map((d, i) => (
                  <p key={i} className="text-xs text-amber-800 flex gap-1.5">
                    <span className="shrink-0 font-bold">!</span>{d}
                  </p>
                ))}
              </div>
            )}
          </button>
        </div>
      </div>
    );
  }

  // ── synthesis.started ─────────────────────────────────────────────────────
  if (evt.event_type === "synthesis.started") {
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-purple-500 flex items-center justify-center shrink-0 mt-1">
          <Sparkles className="h-4 w-4 text-white" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Supervisor")}</span>
            <span className="text-xs text-purple-600 bg-purple-50 px-1.5 py-0.5 rounded border border-purple-200">synthesizing</span>
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <div className="bg-purple-50 border border-purple-200 rounded-2xl rounded-tl-sm px-4 py-3 text-sm text-purple-900">
            <div className="flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 text-purple-500 animate-spin shrink-0" />
              <span>{String(p?.message ?? "Synthesizing final answer…")}</span>
            </div>
            {!!p?.worker_count && (
              <p className="text-xs text-purple-600 mt-1.5">
                Combining {String(p.worker_count)} worker output{Number(p.worker_count) !== 1 ? "s" : ""}
                {!!p?.has_review ? " + reviewer assessment" : ""} into a unified answer
              </p>
            )}
          </div>
        </div>
      </div>
    );
  }

  // ── synthesis.completed — final answer ────────────────────────────────────
  if (evt.event_type === "synthesis.completed") {
    const findings = (p?.findings as string[] | undefined) ?? [];
    const recommendations = (p?.recommendations as string[] | undefined) ?? [];
    const confidence = p?.confidence as number | undefined;
    return (
      <div className="flex gap-2.5">
        <div className="h-7 w-7 rounded-full bg-purple-600 flex items-center justify-center shrink-0 mt-1">
          <Sparkles className="h-4 w-4 text-white" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-gray-700">{String(p?.agent_name ?? "Supervisor")}</span>
            <span className="text-xs text-purple-600 bg-purple-50 px-1.5 py-0.5 rounded border border-purple-200 font-medium">✨ Final Answer</span>
            {confidence !== undefined && (
              <span className={cn("text-xs px-1.5 py-0.5 rounded font-medium",
                confidence >= 0.75 ? "bg-green-100 text-green-700" :
                confidence >= 0.50 ? "bg-amber-100 text-amber-700" :
                "bg-red-100 text-red-700"
              )}>{Math.round(confidence * 100)}%</span>
            )}
            <span className="text-xs text-gray-400">{formatRelativeTime(evt.created_at)}</span>
          </div>
          <button
            onClick={onToggle}
            className="w-full text-left bg-gradient-to-b from-purple-50 to-purple-50/60 border border-purple-300 hover:border-purple-400 rounded-2xl rounded-tl-sm px-4 py-4 text-sm transition shadow-sm"
          >
            {!!p?.summary && (
              <p className="text-purple-950 leading-relaxed text-sm font-medium">
                {String(p.summary)}
              </p>
            )}
            {(findings.length > 0 || recommendations.length > 0) && (
              <div className="mt-2 flex items-center gap-1 text-xs text-purple-500">
                {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                {expanded ? "Hide" : "Show"} key points
                {findings.length > 0 && <span className="ml-1 bg-purple-100 text-purple-700 px-1.5 py-0.5 rounded">{findings.length} findings</span>}
                {recommendations.length > 0 && <span className="ml-1 bg-green-100 text-green-700 px-1.5 py-0.5 rounded">{recommendations.length} recs</span>}
              </div>
            )}
            {expanded && (findings.length > 0 || recommendations.length > 0) && (
              <div className="mt-3 border-t border-purple-200 pt-3 space-y-3">
                {findings.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-purple-700 mb-1.5 flex items-center gap-1">
                      <Lightbulb className="h-3.5 w-3.5" /> Key Findings
                    </p>
                    <ul className="space-y-1">
                      {findings.map((f, i) => (
                        <li key={i} className="text-xs text-purple-900 flex gap-1.5">
                          <span className="text-purple-400 shrink-0">›</span>{f}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {recommendations.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-green-700 mb-1.5 flex items-center gap-1">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Recommendations
                    </p>
                    <ul className="space-y-1">
                      {recommendations.map((r, i) => (
                        <li key={i} className="text-xs text-gray-800 flex gap-1.5">
                          <span className="text-green-500 shrink-0">✓</span>{r}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </button>
        </div>
      </div>
    );
  }

  // ── Fallback (shouldn't normally render in convo tab) ─────────────────────
  return null;
}

// ── Export helpers ────────────────────────────────────────────────────────────

/**
 * Build a Markdown document from the run's final output + all task outputs.
 * This is what gets saved when the user clicks "Download".
 */
function buildMarkdownExport(
  run: import("@/lib/api").Run,
  outputs: TaskOutput[],
): string {
  const lines: string[] = [];
  const created = run.created_at ? new Date(run.created_at).toLocaleString() : "—";
  const completed = run.completed_at ? new Date(run.completed_at).toLocaleString() : "—";

  lines.push(`# AgentOS Run Result`);
  lines.push(``);
  lines.push(`**Request:** ${run.user_request}`);
  lines.push(`**Run ID:** ${run.id}`);
  lines.push(`**Started:** ${created}`);
  lines.push(`**Completed:** ${completed}`);
  lines.push(`**Status:** ${run.status}`);
  lines.push(``);

  // ── Final Answer ──────────────────────────────────────────────────────────
  if (run.final_output) {
    const fo = run.final_output;
    lines.push(`---`);
    lines.push(``);
    lines.push(`## Final Answer`);
    lines.push(``);
    if (fo.summary) lines.push(String(fo.summary));
    const findings = (fo.findings as string[] | undefined) ?? [];
    const recs     = (fo.recommendations as string[] | undefined) ?? [];
    const risks    = (fo.risks as string[] | undefined) ?? [];
    if (findings.length) {
      lines.push(``);
      lines.push(`### Key Findings`);
      findings.forEach(f => lines.push(`- ${f}`));
    }
    if (recs.length) {
      lines.push(``);
      lines.push(`### Recommendations`);
      recs.forEach(r => lines.push(`- ${r}`));
    }
    if (risks.length) {
      lines.push(``);
      lines.push(`### Risks / Caveats`);
      risks.forEach(r => lines.push(`- ${r}`));
    }
    if (fo.confidence !== undefined) {
      lines.push(``);
      lines.push(`*Confidence: ${Math.round(Number(fo.confidence) * 100)}%*`);
    }
    lines.push(``);
  }

  // ── Task outputs ──────────────────────────────────────────────────────────
  if (outputs.length > 0) {
    lines.push(`---`);
    lines.push(``);
    lines.push(`## Task Results`);
    lines.push(``);
    outputs.forEach((out, i) => {
      lines.push(`### ${i + 1}. ${out.task_title}`);
      lines.push(``);
      lines.push(`**Objective:** ${out.task_objective}`);
      lines.push(`**Status:** ${out.task_status}`);
      if (out.model_name_used) lines.push(`**Model:** ${out.model_name_used}`);
      if (out.confidence !== null && out.confidence !== undefined)
        lines.push(`**Confidence:** ${Math.round(out.confidence * 100)}%`);
      lines.push(``);
      if (out.output?.summary) lines.push(String(out.output.summary));
      const oFindings = (out.output?.findings as string[] | undefined) ?? [];
      const oRecs     = (out.output?.recommendations as string[] | undefined) ?? [];
      if (oFindings.length) {
        lines.push(``);
        lines.push(`**Findings:**`);
        oFindings.forEach(f => lines.push(`- ${f}`));
      }
      if (oRecs.length) {
        lines.push(``);
        lines.push(`**Recommendations:**`);
        oRecs.forEach(r => lines.push(`- ${r}`));
      }
      lines.push(``);
    });
  }

  // ── Raw JSON (full data) ──────────────────────────────────────────────────
  lines.push(`---`);
  lines.push(``);
  lines.push(`## Raw Output (JSON)`);
  lines.push(``);
  lines.push("```json");
  lines.push(JSON.stringify(run.final_output ?? {}, null, 2));
  lines.push("```");

  return lines.join("\n");
}

function triggerDownload(content: string, filename: string, mimeType = "text/markdown") {
  const blob = new Blob([content], { type: mimeType });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement("a");
  a.href     = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// ── FinalAnswerCard (results tab) ────────────────────────────────────────────

function FinalAnswerCard({ finalOutput, run, outputs }: {
  finalOutput: NonNullable<import("@/lib/api").Run["final_output"]>;
  run: import("@/lib/api").Run;
  outputs: TaskOutput[];
}) {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied]     = useState(false);
  const findings       = (finalOutput.findings as string[] | undefined) ?? [];
  const recommendations = (finalOutput.recommendations as string[] | undefined) ?? [];
  const risks          = (finalOutput.risks as string[] | undefined) ?? [];
  const confidence     = finalOutput.confidence as number | undefined;

  const handleCopy = async () => {
    const text = [
      finalOutput.summary,
      findings.length      ? "\nFindings:\n" + findings.map(f => `• ${f}`).join("\n") : "",
      recommendations.length ? "\nRecommendations:\n" + recommendations.map(r => `• ${r}`).join("\n") : "",
      risks.length         ? "\nRisks:\n" + risks.map(r => `• ${r}`).join("\n") : "",
    ].filter(Boolean).join("\n");
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownload = () => {
    const md = buildMarkdownExport(run, outputs);
    const slug = run.user_request.slice(0, 40).replace(/[^a-z0-9]+/gi, "-").toLowerCase();
    triggerDownload(md, `agentos-result-${slug}.md`);
  };

  const handleDownloadJSON = () => {
    const payload = {
      run_id:       run.id,
      user_request: run.user_request,
      status:       run.status,
      created_at:   run.created_at,
      completed_at: run.completed_at,
      final_output: run.final_output,
      task_outputs: outputs,
    };
    triggerDownload(JSON.stringify(payload, null, 2), `agentos-result-${run.id.slice(0, 8)}.json`, "application/json");
  };

  return (
    <div className="border border-purple-300 bg-gradient-to-b from-purple-50 to-white rounded-2xl overflow-hidden shadow-sm">
      {/* Header */}
      <div className="flex items-center gap-2.5 px-4 py-3 bg-purple-600">
        <Sparkles className="h-4 w-4 text-purple-100 shrink-0" />
        <span className="text-sm font-semibold text-white flex-1">Final Answer</span>
        {confidence !== undefined && (
          <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium",
            confidence >= 0.75 ? "bg-green-200 text-green-800" :
            confidence >= 0.50 ? "bg-amber-200 text-amber-800" :
            "bg-red-200 text-red-800"
          )}>{Math.round(confidence * 100)}% confidence</span>
        )}
        {/* Action buttons */}
        <div className="flex items-center gap-1 ml-2">
          <button
            type="button"
            onClick={handleCopy}
            title="Copy final answer to clipboard"
            className="p-1.5 rounded-lg bg-purple-500 hover:bg-purple-400 text-white transition"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={handleDownload}
            title="Download as Markdown (.md)"
            className="flex items-center gap-1 px-2 py-1.5 rounded-lg bg-purple-500 hover:bg-purple-400 text-white text-xs transition"
          >
            <Download className="h-3.5 w-3.5" />
            .md
          </button>
          <button
            type="button"
            onClick={handleDownloadJSON}
            title="Download raw data as JSON"
            className="flex items-center gap-1 px-2 py-1.5 rounded-lg bg-purple-500 hover:bg-purple-400 text-white text-xs transition"
          >
            <Download className="h-3.5 w-3.5" />
            .json
          </button>
        </div>
      </div>

      {/* Summary */}
      <div className="px-4 py-4">
        {finalOutput.summary ? (
          <p className="text-sm text-gray-900 leading-relaxed whitespace-pre-wrap">
            {String(finalOutput.summary)}
          </p>
        ) : (
          <p className="text-sm text-gray-400 italic">No summary available.</p>
        )}

        {/* Toggle more details */}
        {(findings.length > 0 || recommendations.length > 0 || risks.length > 0) && (
          <button
            type="button"
            onClick={() => setExpanded(!expanded)}
            className="mt-3 flex items-center gap-1 text-xs text-purple-600 hover:text-purple-800 transition"
          >
            {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            {expanded ? "Hide" : "Show"} key points
            {findings.length > 0 && <span className="ml-1 bg-purple-100 text-purple-700 px-1.5 py-0.5 rounded">{findings.length} findings</span>}
            {recommendations.length > 0 && <span className="bg-green-100 text-green-700 px-1.5 py-0.5 rounded">{recommendations.length} recommendations</span>}
            {risks.length > 0 && <span className="bg-red-100 text-red-700 px-1.5 py-0.5 rounded">{risks.length} risks</span>}
          </button>
        )}

        {expanded && (
          <div className="mt-4 space-y-4 border-t border-purple-100 pt-4">
            {findings.length > 0 && (
              <section>
                <h4 className="text-xs font-semibold text-purple-700 uppercase tracking-wide mb-2 flex items-center gap-1">
                  <Lightbulb className="h-3.5 w-3.5" /> Key Findings
                </h4>
                <ul className="space-y-1.5">
                  {findings.map((f, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm text-gray-800">
                      <span className="text-purple-400 shrink-0 mt-0.5 font-bold">›</span>
                      <span>{f}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {recommendations.length > 0 && (
              <section>
                <h4 className="text-xs font-semibold text-green-700 uppercase tracking-wide mb-2 flex items-center gap-1">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Recommendations
                </h4>
                <ul className="space-y-1.5">
                  {recommendations.map((r, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm text-gray-800">
                      <span className="text-green-500 shrink-0 mt-0.5">✓</span>
                      <span>{r}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {risks.length > 0 && (
              <section>
                <h4 className="text-xs font-semibold text-red-700 uppercase tracking-wide mb-2 flex items-center gap-1">
                  <ShieldAlert className="h-3.5 w-3.5" /> Risks &amp; Caveats
                </h4>
                <ul className="space-y-1.5">
                  {risks.map((r, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm text-gray-800">
                      <span className="text-red-400 shrink-0 mt-0.5">⚠</span>
                      <span>{r}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Artifact helpers ──────────────────────────────────────────────────────────

const isHtmlArtifact = (art: RunArtifact) =>
  art.content_type === "text/html" || art.filename.endsWith(".html");

// ── HtmlPreviewSection ────────────────────────────────────────────────────────

function HtmlPreviewSection({ artifacts }: { artifacts: RunArtifact[] }) {
  const htmlArtifacts = artifacts.filter(isHtmlArtifact);
  const [activeId, setActiveId] = useState<string | null>(htmlArtifacts[0]?.id ?? null);

  if (!htmlArtifacts.length) return null;

  const active = htmlArtifacts.find((a) => a.id === activeId) ?? htmlArtifacts[0];

  return (
    <div className="mb-4 border border-emerald-200 rounded-2xl overflow-hidden shadow-sm">
      {/* Tab bar */}
      <div className="flex items-center gap-1 px-3 py-2 bg-emerald-600 overflow-x-auto">
        <span className="text-white text-sm font-semibold mr-2 shrink-0">🌐 HTML Preview</span>
        {htmlArtifacts.map((art) => (
          <button
            key={art.id}
            onClick={() => setActiveId(art.id)}
            className={cn(
              "px-3 py-1 text-xs rounded-lg transition whitespace-nowrap shrink-0",
              activeId === art.id
                ? "bg-white text-emerald-700 font-semibold"
                : "text-emerald-100 hover:bg-emerald-500"
            )}
          >
            {art.filename}
          </button>
        ))}
        <div className="flex-1" />
        <a
          href={artifactsApi.contentUrl(active.id)}
          download={active.filename}
          className="flex items-center gap-1 px-2.5 py-1 bg-emerald-500 hover:bg-emerald-400 text-white text-xs rounded-lg transition shrink-0 ml-2"
        >
          <Download className="h-3 w-3" />
          Download
        </a>
      </div>
      {/* Rendered preview */}
      <iframe
        key={activeId}
        src={artifactsApi.contentUrl(active.id)}
        sandbox="allow-scripts"
        className="w-full bg-white block"
        style={{ height: 520 }}
        title={active.filename}
      />
    </div>
  );
}

// ── ArtifactsPanel ───────────────────────────────────────────────────────────

function fileIcon(contentType: string): string {
  if (contentType.startsWith("image/")) return "🖼";
  if (contentType === "application/json") return "{}";
  if (contentType.includes("javascript") || contentType.includes("typescript")) return "⚡";
  if (contentType === "text/html") return "🌐";
  if (contentType === "text/css") return "🎨";
  if (contentType.includes("python")) return "🐍";
  if (contentType === "text/markdown") return "📝";
  if (contentType === "application/zip") return "📦";
  return "📄";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function ArtifactsPanel({ artifacts, runId }: { artifacts: RunArtifact[]; runId: string }) {
  const zipUrl = artifactsApi.zipUrl(runId);

  return (
    <div className="mt-6 border border-blue-200 bg-blue-50/40 rounded-2xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center gap-2.5 px-4 py-3 bg-blue-600">
        <FileText className="h-4 w-4 text-blue-100 shrink-0" />
        <span className="text-sm font-semibold text-white flex-1">
          Generated Files ({artifacts.length})
        </span>
        <a
          href={zipUrl}
          download
          className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-500 hover:bg-blue-400 text-white text-xs rounded-lg transition"
        >
          <Download className="h-3.5 w-3.5" />
          Download all (.zip)
        </a>
      </div>

      {/* File list */}
      <div className="divide-y divide-blue-100">
        {artifacts.map((art) => (
          <div key={art.id} className="flex items-center gap-3 px-4 py-3">
            <span className="text-lg shrink-0 w-6 text-center">{fileIcon(art.content_type)}</span>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-gray-900 truncate">{art.filename}</p>
              {art.description && (
                <p className="text-xs text-gray-500 truncate">{art.description}</p>
              )}
              <p className="text-xs text-gray-400">{art.content_type} · {formatBytes(art.size_bytes)}</p>
            </div>
            <a
              href={artifactsApi.contentUrl(art.id)}
              download={art.filename}
              className="flex items-center gap-1 px-2.5 py-1.5 border border-blue-200 text-blue-600 hover:bg-blue-100 text-xs rounded-lg transition shrink-0"
            >
              <Download className="h-3 w-3" />
              Download
            </a>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── TaskCard (timeline sidebar) ───────────────────────────────────────────────

function TaskCard({ task, index, output, expanded, onToggle }: {
  task: Task; index: number; output: TaskOutput | null; expanded: boolean; onToggle: () => void;
}) {
  const hasOutput = output?.output !== null;
  return (
    <div className={cn(
      "rounded-xl border text-xs transition",
      task.status === "running"                                ? "border-blue-200 bg-blue-50" :
      task.status === "approved" || task.status === "output_ready" ? "border-green-200 bg-green-50" :
      task.status === "failed"   || task.status === "rejected"     ? "border-red-200 bg-red-50" :
      "border-gray-200 bg-white"
    )}>
      <div className={cn("flex items-start gap-2 px-3 py-2.5 cursor-pointer", hasOutput && "hover:opacity-90")} onClick={() => hasOutput && onToggle()}>
        <span className="text-gray-400 font-mono shrink-0">{index}.</span>
        {taskStatusIcon(task.status)}
        <div className="flex-1 min-w-0">
          <p className="font-medium text-gray-800 line-clamp-2 leading-tight">{task.title}</p>
          {task.status === "running" && (
            <p className="text-violet-500 mt-0.5 flex items-center gap-1"><Brain className="h-3 w-3 animate-pulse" />Working…</p>
          )}
          {hasOutput && output?.confidence !== null && output?.confidence !== undefined && (
            <div className="mt-1.5"><ConfidenceBar value={output.confidence} /></div>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <span className={cn("px-1.5 py-0.5 rounded font-medium", statusColor(task.status))}>{task.status.replace(/_/g, " ")}</span>
          {hasOutput && (expanded ? <ChevronDown className="h-3 w-3 text-gray-400" /> : <ChevronRight className="h-3 w-3 text-gray-400" />)}
        </div>
      </div>
      {expanded && hasOutput && output?.output && (
        <div className="border-t px-3 py-2 space-y-1.5 bg-white/60">
          {output.output.summary && <p className="text-gray-700 leading-relaxed line-clamp-4">{String(output.output.summary)}</p>}
          {output.model_name_used && <p className="text-gray-400 flex items-center gap-1"><Cpu className="h-3 w-3" />{output.model_name_used}</p>}
        </div>
      )}
    </div>
  );
}

// ── TaskResultCard (results tab) ──────────────────────────────────────────────

function TaskResultCard({ output, index }: { output: TaskOutput; index: number }) {
  const [expanded, setExpanded] = useState(false);
  const out = output.output;

  const isSuccess = output.task_status === "output_ready" || output.task_status === "approved";
  const isFailed  = output.task_status === "failed" || output.task_status === "rejected";
  const isPending = output.task_status === "pending" || output.task_status === "assigned";
  const isRunning = output.task_status === "running";

  return (
    <div className={cn(
      "border rounded-xl overflow-hidden transition-shadow hover:shadow-sm",
      isSuccess ? "border-green-200" :
      isFailed  ? "border-red-200"   :
      "border-gray-200"
    )}>
      {/* ── Header — always clickable ──────────────────────────────────────── */}
      <button
        type="button"
        className={cn(
          "w-full text-left flex items-start gap-3 px-4 py-3.5 transition-colors",
          isSuccess ? "bg-green-50 hover:bg-green-100" :
          isFailed  ? "bg-red-50  hover:bg-red-100"   :
          "bg-gray-50 hover:bg-gray-100"
        )}
        onClick={() => setExpanded(!expanded)}
      >
        <span className="text-gray-400 text-xs font-mono mt-0.5 shrink-0 w-5">{index}.</span>

        <div className="flex-1 min-w-0">
          {/* Title */}
          <p className="text-sm font-semibold text-gray-900 leading-snug">{output.task_title}</p>

          {/* Objective — single line collapsed, full text expanded */}
          <p className={cn(
            "text-xs text-gray-500 mt-0.5 leading-relaxed",
            !expanded && "line-clamp-2"
          )}>
            {output.task_objective}
          </p>

          {/* Quick summary preview when collapsed and output available */}
          {!expanded && out?.summary && (
            <p className="text-xs text-gray-600 mt-1 line-clamp-2 italic">
              {String(out.summary)}
            </p>
          )}

          {/* Confidence bar below text when collapsed */}
          {output.confidence !== null && output.confidence !== undefined && (
            <div className="mt-2 max-w-[200px]">
              <ConfidenceBar value={output.confidence} />
            </div>
          )}
        </div>

        {/* Right side: status + chevron */}
        <div className="flex items-center gap-2 shrink-0 ml-2">
          <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium whitespace-nowrap", statusColor(output.task_status))}>
            {output.task_status.replace(/_/g, " ")}
          </span>
          <span className="text-gray-400">
            {expanded
              ? <ChevronDown className="h-4 w-4" />
              : <ChevronRight className="h-4 w-4" />}
          </span>
        </div>
      </button>

      {/* ── Pending / running state ─────────────────────────────────────────── */}
      {(isRunning || isPending) && (
        <div className="px-4 py-2.5 text-xs text-gray-400 flex items-center gap-1.5 border-t border-gray-100">
          {isRunning
            ? <><Loader2 className="h-3.5 w-3.5 animate-spin text-blue-400" />Agent is processing this task…</>
            : <><Clock className="h-3.5 w-3.5" />Waiting to be assigned…</>}
        </div>
      )}

      {/* ── Expanded body ───────────────────────────────────────────────────── */}
      {expanded && (
        <div className="bg-white border-t border-gray-100 px-4 py-4 space-y-4 text-sm">

          {/* No output recorded */}
          {!out && !isRunning && !isPending && (
            <div className="flex items-center gap-1.5 text-xs text-gray-400 py-1">
              <AlertCircle className="h-3.5 w-3.5" /> No output recorded for this task
            </div>
          )}

          {out && (
            <>
              {/* Summary */}
              {out.summary && (
                <section>
                  <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <FileText className="h-3.5 w-3.5" /> Summary
                  </h4>
                  <p className="text-gray-800 leading-relaxed">{String(out.summary)}</p>
                </section>
              )}

              {/* Confidence */}
              {output.confidence !== null && output.confidence !== undefined && (
                <section>
                  <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <BarChart2 className="h-3.5 w-3.5" /> Confidence
                  </h4>
                  <ConfidenceBar value={output.confidence} />
                </section>
              )}

              {/* Findings */}
              {Array.isArray(out.findings) && out.findings.length > 0 && (
                <section>
                  <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <Lightbulb className="h-3.5 w-3.5" /> Findings
                  </h4>
                  <ul className="space-y-1.5">
                    {(out.findings as string[]).map((f, i) => (
                      <li key={i} className="flex items-start gap-2 text-gray-700">
                        <span className="text-blue-400 shrink-0 mt-0.5 font-bold">›</span>
                        <span>{f}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {/* Recommendations */}
              {Array.isArray(out.recommendations) && out.recommendations.length > 0 && (
                <section>
                  <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5" /> Recommendations
                  </h4>
                  <ul className="space-y-1.5">
                    {(out.recommendations as string[]).map((r, i) => (
                      <li key={i} className="flex items-start gap-2 text-gray-700">
                        <span className="text-green-500 shrink-0 mt-0.5">✓</span>
                        <span>{r}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {/* Risks */}
              {Array.isArray(out.risks) && out.risks.length > 0 && (
                <section>
                  <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <ShieldAlert className="h-3.5 w-3.5" /> Risks
                  </h4>
                  <ul className="space-y-1.5">
                    {(out.risks as string[]).map((r, i) => (
                      <li key={i} className="flex items-start gap-2 text-gray-700">
                        <span className="text-red-400 shrink-0 mt-0.5">⚠</span>
                        <span>{r}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {/* Assumptions */}
              {Array.isArray(out.assumptions) && out.assumptions.length > 0 && (
                <section>
                  <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <Info className="h-3.5 w-3.5" /> Assumptions
                  </h4>
                  <ul className="space-y-1.5">
                    {(out.assumptions as string[]).map((a, i) => (
                      <li key={i} className="flex items-start gap-2 text-gray-600">
                        <span className="text-gray-400 shrink-0 mt-0.5">·</span>
                        <span>{a}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {/* Deviation flags */}
              {output.deviation_flags?.length > 0 && (
                <section className="bg-amber-50 border border-amber-200 rounded-lg p-3">
                  <h4 className="text-xs font-semibold text-amber-700 uppercase tracking-wide mb-1.5 flex items-center gap-1">
                    <AlertTriangle className="h-3.5 w-3.5" /> Deviation Flags
                  </h4>
                  <ul className="space-y-1">
                    {output.deviation_flags.map((f, i) => (
                      <li key={i} className="text-amber-800 flex items-start gap-1.5 text-xs">
                        <span className="shrink-0 font-bold">!</span>{f}
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {/* needs_review / needs_clarification badges */}
              {(out.needs_review || out.needs_clarification) && (
                <div className="flex gap-2 flex-wrap">
                  {out.needs_review && (
                    <span className="flex items-center gap-1 text-xs bg-amber-100 text-amber-700 px-2.5 py-1 rounded-full border border-amber-200">
                      <Info className="h-3 w-3" /> Needs review
                    </span>
                  )}
                  {out.needs_clarification && (
                    <span className="flex items-center gap-1 text-xs bg-blue-100 text-blue-700 px-2.5 py-1 rounded-full border border-blue-200">
                      <MessageSquare className="h-3 w-3" /> Needs clarification
                    </span>
                  )}
                </div>
              )}

              {/* Footer: model + time */}
              <div className="flex items-center gap-4 pt-2 border-t border-gray-100 text-xs text-gray-400">
                {output.model_name_used && (
                  <span className="flex items-center gap-1">
                    <Cpu className="h-3 w-3" /> {output.model_name_used}
                  </span>
                )}
                {output.output_created_at && (
                  <span>{formatRelativeTime(output.output_created_at)}</span>
                )}
              </div>
            </>
          )}

          {/* Collapse button */}
          <button
            type="button"
            onClick={() => setExpanded(false)}
            className="w-full flex items-center justify-center gap-1 text-xs text-gray-400 hover:text-gray-600 py-1 transition-colors"
          >
            <ChevronDown className="h-3.5 w-3.5 rotate-180" />
            Collapse
          </button>
        </div>
      )}
    </div>
  );
}
