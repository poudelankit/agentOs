import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { formatDistanceToNow, format } from "date-fns";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatRelativeTime(dateStr: string): string {
  return formatDistanceToNow(new Date(dateStr), { addSuffix: true });
}

export function formatDate(dateStr: string): string {
  return format(new Date(dateStr), "MMM d, yyyy HH:mm");
}

export function statusColor(status: string): string {
  const map: Record<string, string> = {
    active: "bg-green-100 text-green-800",
    running: "bg-blue-100 text-blue-800",
    agent_execution: "bg-blue-100 text-blue-800",
    completed: "bg-green-100 text-green-800",
    approved: "bg-green-100 text-green-800",
    failed: "bg-red-100 text-red-800",
    rejected: "bg-red-100 text-red-800",
    paused_by_human: "bg-yellow-100 text-yellow-800",
    pending: "bg-gray-100 text-gray-800",
    planning: "bg-purple-100 text-purple-800",
    cancelled: "bg-gray-100 text-gray-500",
    output_ready: "bg-cyan-100 text-cyan-800",
    under_review: "bg-orange-100 text-orange-800",
    needs_revision: "bg-amber-100 text-amber-800",
    interrupted: "bg-pink-100 text-pink-800",
    closed: "bg-green-100 text-green-800",
    open: "bg-red-100 text-red-800",
    half_open: "bg-yellow-100 text-yellow-800",
  };
  return map[status] ?? "bg-gray-100 text-gray-700";
}

export function authorityBadge(level: string): string {
  const map: Record<string, string> = {
    super: "bg-purple-100 text-purple-800 border-purple-200",
    reviewer: "bg-blue-100 text-blue-800 border-blue-200",
    worker: "bg-gray-100 text-gray-800 border-gray-200",
  };
  return map[level] ?? "bg-gray-100 text-gray-700";
}
