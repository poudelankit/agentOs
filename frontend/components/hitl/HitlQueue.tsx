"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, Clock, User, Bot, CheckCircle2, XCircle,
  ChevronDown, ChevronRight,
} from "lucide-react";
import { hitl, type HitlRequest } from "@/lib/api";
import { cn, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";
import { useState } from "react";

interface HitlQueueProps {
  requests: HitlRequest[];
  projectId: string;
}

const REQUEST_TYPE_LABELS: Record<string, string> = {
  approval: "Action approval",
  context: "Context clarification",
  budget: "Budget approval",
  tool_permission: "Tool permission",
  security_review: "Security review",
};

const TIMEOUT_ACTION_LABELS: Record<string, string> = {
  auto_reject: "Auto-reject",
  pause_run: "Pause run",
  escalate_to_owner: "Escalate to owner",
  fallback_to_super_agent: "Agent decides",
  archive_run: "Archive run",
};

export function HitlQueue({ requests, projectId }: HitlQueueProps) {
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const approve = useMutation({
    mutationFn: (id: string) => hitl.approve(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hitl", projectId] });
      toast.success("Request approved");
    },
    onError: () => toast.error("Failed to approve"),
  });

  const reject = useMutation({
    mutationFn: (id: string) => hitl.reject(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hitl", projectId] });
      toast.success("Request rejected");
    },
    onError: () => toast.error("Failed to reject"),
  });

  const toggle = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  if (!requests.length) {
    return (
      <div className="text-center py-16 bg-white rounded-2xl border">
        <CheckCircle2 className="h-10 w-10 mx-auto mb-3 text-green-200" />
        <p className="font-medium text-gray-700">No pending approvals</p>
        <p className="text-sm text-gray-500 mt-1">All clear — your agents are working autonomously</p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {requests.map((req) => {
        const isExpanded = expanded.has(req.id);
        const expiresAt = new Date(req.expires_at);
        const now = new Date();
        const urgentThreshold = 30 * 60 * 1000; // 30 min
        const isUrgent = expiresAt.getTime() - now.getTime() < urgentThreshold;
        const isExpired = expiresAt < now;

        return (
          <div
            key={req.id}
            className={cn(
              "bg-white border rounded-xl overflow-hidden",
              isUrgent && !isExpired && "border-amber-300",
              isExpired && "border-red-300 opacity-75"
            )}
          >
            <div className="px-6 py-4">
              <div className="flex items-start gap-4">
                <div className={cn(
                  "p-2 rounded-lg shrink-0",
                  isExpired ? "bg-red-50" : isUrgent ? "bg-amber-50" : "bg-blue-50"
                )}>
                  <AlertTriangle className={cn(
                    "h-5 w-5",
                    isExpired ? "text-red-500" : isUrgent ? "text-amber-500 animate-pulse" : "text-blue-500"
                  )} />
                </div>

                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1 flex-wrap">
                    <span className={cn(
                      "text-xs px-2 py-0.5 rounded-full font-medium",
                      isExpired ? "bg-red-100 text-red-700" :
                      isUrgent ? "bg-amber-100 text-amber-700" :
                      "bg-blue-100 text-blue-700"
                    )}>
                      {REQUEST_TYPE_LABELS[req.request_type] ?? req.request_type}
                    </span>
                    <span className="text-xs text-gray-400 flex items-center gap-1">
                      {req.requested_by_type === "agent"
                        ? <><Bot className="h-3 w-3" /> Agent</>
                        : <><User className="h-3 w-3" /> User</>
                      }
                    </span>
                  </div>

                  <p className="text-sm font-medium text-gray-900 mb-1">{req.prompt}</p>

                  <div className="flex items-center gap-3 text-xs text-gray-500">
                    <span className="flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {isExpired ? "Expired" : `Expires ${formatRelativeTime(req.expires_at)}`}
                    </span>
                    <span>
                      If no action: {TIMEOUT_ACTION_LABELS[req.timeout_action] ?? req.timeout_action}
                    </span>
                    <span>Created {formatRelativeTime(req.created_at)}</span>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button onClick={() => toggle(req.id)} className="p-1.5 rounded hover:bg-gray-100 text-gray-400">
                    {isExpanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  </button>
                  {!isExpired && (
                    <>
                      <button
                        onClick={() => reject.mutate(req.id)}
                        disabled={reject.isPending}
                        className="flex items-center gap-1.5 px-3 py-1.5 border border-red-200 text-red-600 rounded-lg text-xs hover:bg-red-50 disabled:opacity-50 transition"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Reject
                      </button>
                      <button
                        onClick={() => approve.mutate(req.id)}
                        disabled={approve.isPending}
                        className="flex items-center gap-1.5 px-3 py-1.5 bg-green-600 text-white rounded-lg text-xs hover:bg-green-700 disabled:opacity-50 transition"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Approve
                      </button>
                    </>
                  )}
                </div>
              </div>
            </div>

            {isExpanded && req.context_data && (
              <div className="border-t bg-gray-50 px-6 py-3">
                <p className="text-xs font-semibold text-gray-500 uppercase mb-2">Context</p>
                <pre className="text-xs text-gray-600 bg-white rounded-lg p-3 border overflow-x-auto">
                  {JSON.stringify(req.context_data, null, 2)}
                </pre>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
