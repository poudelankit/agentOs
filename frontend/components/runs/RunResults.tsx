"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronUp,
  CheckCircle2,
  AlertTriangle,
  Lightbulb,
  ListChecks,
  ShieldAlert,
  BookOpen,
  Cpu,
  MessageSquare,
  HelpCircle,
  Loader2,
} from "lucide-react";
import { runs, type TaskOutput } from "@/lib/api";
import { cn } from "@/lib/utils";

// ── helpers ──────────────────────────────────────────────────────────────────

function ConfidenceBadge({ value }: { value: number | null }) {
  if (value === null) return null;
  const pct = Math.round(value * 100);
  const color =
    pct >= 75 ? "bg-green-100 text-green-700 border-green-200"
    : pct >= 50 ? "bg-yellow-100 text-yellow-700 border-yellow-200"
    : "bg-red-100 text-red-700 border-red-200";
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full border", color)}>
      {pct}% confidence
    </span>
  );
}

function StringList({ items, icon: Icon, label, color = "text-gray-600" }: {
  items: string[];
  icon: React.ElementType;
  label: string;
  color?: string;
}) {
  if (!items.length) return null;
  return (
    <div>
      <p className="flex items-center gap-1.5 text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">
        <Icon className={cn("h-3.5 w-3.5", color)} />
        {label}
      </p>
      <ul className="space-y-1.5">
        {items.map((item, i) => (
          <li key={i} className="flex items-start gap-2 text-sm text-gray-700">
            <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-gray-300 shrink-0" />
            <span className="leading-relaxed">{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ── single task result card ───────────────────────────────────────────────────

function TaskResultCard({ item, index }: { item: TaskOutput; index: number }) {
  const [expanded, setExpanded] = useState(false);
  const out = item.output;

  const findings     = out?.findings       ?? [];
  const recommendations = out?.recommendations ?? [];
  const risks        = out?.risks          ?? [];
  const assumptions  = out?.assumptions    ?? [];
  const deviations   = item.deviation_flags ?? [];
  const hasDetails   = findings.length + recommendations.length + risks.length + assumptions.length > 0;

  const statusColor =
    item.task_status === "output_ready" || item.task_status === "approved"
      ? "border-green-200 bg-green-50"
      : item.task_status === "rejected"
      ? "border-red-200 bg-red-50"
      : "border-gray-200 bg-white";

  return (
    <div className={cn("border rounded-xl overflow-hidden", statusColor)}>
      {/* card header */}
      <div className="px-5 pt-4 pb-3">
        <div className="flex items-start justify-between gap-3 mb-2">
          <div className="flex items-center gap-2 min-w-0">
            <span className="shrink-0 text-xs font-mono text-gray-400">{index}.</span>
            <h3 className="text-sm font-semibold text-gray-900 leading-snug truncate">
              {item.task_title}
            </h3>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <ConfidenceBadge value={item.confidence} />
            {item.output_status && (
              <span className={cn(
                "text-xs px-2 py-0.5 rounded-full font-medium border",
                item.output_status === "approved"
                  ? "bg-green-100 text-green-700 border-green-200"
                  : item.output_status === "rejected"
                  ? "bg-red-100 text-red-700 border-red-200"
                  : "bg-gray-100 text-gray-600 border-gray-200"
              )}>
                {item.output_status}
              </span>
            )}
          </div>
        </div>

        {/* deviation flags */}
        {deviations.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mb-2">
            {deviations.map((flag, i) => (
              <span key={i} className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-orange-100 text-orange-700 border border-orange-200">
                <AlertTriangle className="h-3 w-3" />
                {flag}
              </span>
            ))}
          </div>
        )}

        {/* warnings */}
        {(out?.needs_clarification || out?.needs_review) && (
          <div className="flex flex-wrap gap-1.5 mb-2">
            {out?.needs_clarification && (
              <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-blue-100 text-blue-700 border border-blue-200">
                <HelpCircle className="h-3 w-3" />
                Needs clarification
              </span>
            )}
            {out?.needs_review && (
              <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-yellow-100 text-yellow-700 border border-yellow-200">
                <AlertTriangle className="h-3 w-3" />
                Needs review
              </span>
            )}
          </div>
        )}

        {/* summary */}
        {out?.summary ? (
          <p className="text-sm text-gray-700 leading-relaxed">{out.summary}</p>
        ) : !out ? (
          <p className="text-xs text-gray-400 italic">No output produced</p>
        ) : null}
      </div>

      {/* expandable detail sections */}
      {hasDetails && (
        <>
          <button
            onClick={() => setExpanded((v) => !v)}
            className="w-full flex items-center justify-between px-5 py-2.5 border-t bg-white/60 text-xs text-gray-500 hover:bg-gray-50 transition"
          >
            <span className="font-medium">
              {expanded ? "Hide details" : `Show details (${findings.length + recommendations.length + risks.length + assumptions.length} items)`}
            </span>
            {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>

          {expanded && (
            <div className="px-5 pt-3 pb-4 bg-white border-t space-y-4">
              <StringList items={findings}       icon={ListChecks}  label="Findings"        color="text-blue-500" />
              <StringList items={recommendations} icon={Lightbulb}   label="Recommendations" color="text-emerald-500" />
              <StringList items={risks}           icon={ShieldAlert} label="Risks"           color="text-red-500" />
              <StringList items={assumptions}     icon={BookOpen}    label="Assumptions"     color="text-purple-500" />
            </div>
          )}
        </>
      )}

      {/* footer */}
      {item.model_name_used && (
        <div className="px-5 py-2 border-t bg-white/40 flex items-center gap-1.5 text-xs text-gray-400">
          <Cpu className="h-3 w-3" />
          {item.model_name_used}
        </div>
      )}
    </div>
  );
}

// ── main component ────────────────────────────────────────────────────────────

const PLANNING_TITLE = "Create execution plan";

interface RunResultsProps {
  runId: string;
  runStatus: string;
}

export function RunResults({ runId, runStatus }: RunResultsProps) {
  const isTerminal = ["completed", "failed", "cancelled"].includes(runStatus);

  const { data: outputs, isLoading } = useQuery({
    queryKey: ["run-outputs", runId],
    queryFn: () => runs.outputs(runId),
    // Poll while run is active; stop once terminal
    refetchInterval: isTerminal ? false : 5_000,
  });

  // Filter out the internal planning task — it's orchestration, not user-facing output
  const results = (outputs ?? []).filter((o) => o.task_title !== PLANNING_TITLE);
  const withOutput = results.filter((o) => o.output !== null);
  const completedCount = results.filter(
    (o) => o.task_status === "output_ready" || o.task_status === "approved"
  ).length;

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-gray-400 py-6">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading results…
      </div>
    );
  }

  if (!results.length && isTerminal) {
    return (
      <div className="text-center py-10 bg-white rounded-2xl border">
        <MessageSquare className="h-10 w-10 mx-auto mb-3 text-gray-200" />
        <p className="text-sm text-gray-500">No results were produced for this run.</p>
      </div>
    );
  }

  if (!results.length) {
    return (
      <div className="flex items-center gap-2 text-sm text-gray-400 py-6">
        <Loader2 className="h-4 w-4 animate-spin" />
        Waiting for results…
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* section header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 text-green-500" />
          <h2 className="font-semibold text-gray-900">
            Results
          </h2>
          <span className="text-xs text-gray-400">
            {completedCount}/{results.length} completed
          </span>
        </div>
        {withOutput.length > 0 && (
          <span className="text-xs text-gray-400">
            {withOutput.length} output{withOutput.length !== 1 ? "s" : ""}
          </span>
        )}
      </div>

      {/* result cards */}
      <div className="space-y-3">
        {results.map((item, i) => (
          <TaskResultCard key={item.task_id} item={item} index={i + 1} />
        ))}
      </div>
    </div>
  );
}
