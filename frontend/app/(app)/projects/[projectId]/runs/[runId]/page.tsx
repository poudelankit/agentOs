"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Clock, GitBranch, XCircle, RefreshCw } from "lucide-react";
import { runs } from "@/lib/api";
import { cn, statusColor, formatDate, formatRelativeTime } from "@/lib/utils";
import { RunConsole } from "@/components/runs/RunConsole";
import { useState } from "react";
import { useRouter } from "next/navigation";

const MAX_RETRIES = 3;

export default function RunDetailPage() {
  const { projectId, runId } = useParams<{ projectId: string; runId: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [dismissed, setDismissed] = useState(false);

  const { data: run } = useQuery({
    queryKey: ["run", runId],
    queryFn: () => runs.get(runId),
    refetchInterval: 10_000,
  });

  const { data: tasks } = useQuery({
    queryKey: ["run-tasks", runId],
    queryFn: () => runs.tasks(runId),
    refetchInterval: 10_000,
  });

  const retryMutation = useMutation({
    mutationFn: () => runs.retry(runId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["run", runId] });
      queryClient.invalidateQueries({ queryKey: ["run-tasks", runId] });
      setDismissed(false);
    },
  });

  if (!run) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-gray-50">
        <div className="text-gray-400 text-sm">Loading…</div>
      </div>
    );
  }

  const isTerminal = ["completed", "failed", "cancelled", "archived", "interrupted"].includes(run.status);

  return (
    <div className="bg-gray-50 min-h-full">
      {/* Header */}
      <header className="bg-white border-b px-8 py-4">
        <div className="flex items-center gap-3 mb-1">
          <Link
            href={`/projects/${projectId}`}
            className="text-gray-400 hover:text-gray-700 transition"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg font-bold line-clamp-1">{run.user_request}</h1>
              <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium", statusColor(run.status))}>
                {run.status.replace(/_/g, " ")}
              </span>
              {(run.status === "failed" || run.status === "interrupted") && (
                <span className="flex items-center gap-1 text-xs text-red-600 font-medium">
                  <XCircle className="h-3.5 w-3.5" />
                  Run stopped
                </span>
              )}
              {run.status === "failed" && run.retry_count < MAX_RETRIES && (
                <button
                  onClick={() => retryMutation.mutate()}
                  disabled={retryMutation.isPending}
                  className="flex items-center gap-1 text-xs px-2.5 py-1 rounded-full bg-blue-600 text-white font-medium hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition"
                >
                  <RefreshCw className={cn("h-3.5 w-3.5", retryMutation.isPending && "animate-spin")} />
                  {retryMutation.isPending ? "Retrying…" : `Retry${run.retry_count > 0 ? ` (${run.retry_count}/${MAX_RETRIES})` : ""}`}
                </button>
              )}
              {run.status === "failed" && run.retry_count >= MAX_RETRIES && (
                <span className="text-xs text-gray-400">Max retries reached</span>
              )}
            </div>
            <div className="flex items-center gap-4 text-xs text-gray-400 mt-1">
              <span className="flex items-center gap-1">
                <Clock className="h-3 w-3" />
                Started {formatRelativeTime(run.created_at)}
              </span>
              {run.current_phase && (
                <span className="flex items-center gap-1">
                  <GitBranch className="h-3 w-3" />
                  {run.current_phase}
                </span>
              )}
              {run.completed_at && (
                <span>Completed {formatDate(run.completed_at)}</span>
              )}
              {tasks && (
                <span>{tasks.length} task{tasks.length !== 1 ? "s" : ""}</span>
              )}
            </div>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-8 py-8">
        {/* Run console — always shown, can be dismissed once terminal */}
        {!dismissed && (
          <RunConsole
            runId={runId}
            onClose={() => {
              if (isTerminal) {
                setDismissed(true);
              } else {
                router.push(`/projects/${projectId}`);
              }
            }}
          />
        )}

        {/* Task summary cards — shown below console once tasks exist */}
        {tasks && tasks.length > 0 && (
          <div className="mt-8">
            <h2 className="font-semibold mb-4 text-gray-900">Tasks ({tasks.length})</h2>
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {tasks.map((task, i) => (
                <TaskDetailCard key={task.id} task={task} index={i + 1} />
              ))}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

function TaskDetailCard({ task, index }: {
  task: { id: string; title: string; objective: string; status: string; priority: string; assigned_agent_id: string | null };
  index: number;
}) {
  const priorityColors: Record<string, string> = {
    critical: "bg-red-100 text-red-700",
    high: "bg-orange-100 text-orange-700",
    medium: "bg-blue-100 text-blue-700",
    low: "bg-gray-100 text-gray-600",
  };

  return (
    <div className={cn(
      "bg-white border rounded-xl p-4 transition",
      task.status === "running" && "border-blue-300 ring-1 ring-blue-200",
      task.status === "approved" && "border-green-200",
      task.status === "failed" && "border-red-200",
    )}>
      <div className="flex items-start justify-between mb-2">
        <span className="text-xs font-mono text-gray-400">{index}.</span>
        <span className={cn("text-xs px-1.5 py-0.5 rounded-full font-medium", priorityColors[task.priority] ?? priorityColors.medium)}>
          {task.priority}
        </span>
      </div>
      <h3 className="text-sm font-semibold text-gray-900 mb-1 leading-snug">{task.title}</h3>
      <p className="text-xs text-gray-500 line-clamp-2 leading-relaxed">{task.objective}</p>
      <div className="mt-3 flex items-center justify-between">
        <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium", statusColor(task.status))}>
          {task.status.replace(/_/g, " ")}
        </span>
        {task.assigned_agent_id && (
          <span className="text-xs text-gray-400">agent assigned</span>
        )}
      </div>
    </div>
  );
}
