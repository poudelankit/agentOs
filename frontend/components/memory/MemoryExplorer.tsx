"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Database, Search, Archive, ArrowUp, Clock, Tag, Loader2,
} from "lucide-react";
import { memory, type MemoryItem } from "@/lib/api";
import { cn, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

interface MemoryExplorerProps {
  projectId: string;
}

const STATUS_TABS = [
  { value: "official", label: "Official" },
  { value: "draft", label: "Draft" },
  { value: "archived", label: "Archived" },
] as const;

const SOURCE_TYPE_LABELS: Record<string, string> = {
  decision: "Decision",
  task_output: "Task output",
  review: "Review",
  agent_observation: "Observation",
  user_input: "User input",
};

export function MemoryExplorer({ projectId }: MemoryExplorerProps) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<"official" | "draft" | "archived">("official");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<MemoryItem[] | null>(null);
  const [isSearching, setIsSearching] = useState(false);

  const { data: items, isLoading } = useQuery({
    queryKey: ["memory", projectId, status],
    queryFn: () => memory.list(projectId, status),
    enabled: !searchResults,
  });

  const promote = useMutation({
    mutationFn: (id: string) => memory.promote(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["memory", projectId] });
      toast.success("Promoted to official memory");
    },
  });

  const archive = useMutation({
    mutationFn: (id: string) => memory.archive(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["memory", projectId] });
      toast.success("Archived");
    },
  });

  const handleSearch = async () => {
    if (!searchQuery.trim()) { setSearchResults(null); return; }
    setIsSearching(true);
    try {
      const results = await memory.search(projectId, searchQuery);
      setSearchResults(results);
    } catch {
      toast.error("Search failed");
    } finally {
      setIsSearching(false);
    }
  };

  const clearSearch = () => { setSearchQuery(""); setSearchResults(null); };

  const displayedItems = searchResults ?? items ?? [];

  return (
    <div className="space-y-4">
      {/* Search bar */}
      <div className="flex gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
          <input
            className="w-full border rounded-xl pl-9 pr-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Semantic search across project memory…"
            value={searchQuery}
            onChange={(e) => { setSearchQuery(e.target.value); if (!e.target.value) clearSearch(); }}
            onKeyDown={(e) => e.key === "Enter" && handleSearch()}
          />
        </div>
        <button
          onClick={handleSearch}
          disabled={isSearching || !searchQuery}
          className="flex items-center gap-2 px-4 py-2.5 bg-blue-600 text-white rounded-xl text-sm hover:bg-blue-700 disabled:opacity-50 transition"
        >
          {isSearching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
          Search
        </button>
        {searchResults && (
          <button onClick={clearSearch} className="px-4 py-2.5 border rounded-xl text-sm hover:bg-gray-50 text-gray-600 transition">
            Clear
          </button>
        )}
      </div>

      {/* Status tabs (hidden during search) */}
      {!searchResults && (
        <div className="flex gap-1 bg-gray-100 rounded-xl p-1 w-fit">
          {STATUS_TABS.map(({ value, label }) => (
            <button
              key={value}
              onClick={() => setStatus(value)}
              className={cn(
                "px-4 py-1.5 rounded-lg text-sm font-medium transition",
                status === value ? "bg-white shadow text-gray-900" : "text-gray-500 hover:text-gray-700"
              )}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {searchResults && (
        <p className="text-sm text-gray-500">
          {searchResults.length} result{searchResults.length !== 1 ? "s" : ""} for "{searchQuery}"
        </p>
      )}

      {/* Memory list */}
      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-20 bg-white rounded-xl border animate-pulse" />
          ))}
        </div>
      ) : displayedItems.length === 0 ? (
        <div className="text-center py-16 bg-white rounded-2xl border">
          <Database className="h-10 w-10 mx-auto mb-3 text-gray-200" />
          <p className="font-medium text-gray-700">
            {searchResults ? "No matching memories" : `No ${status} memories`}
          </p>
          <p className="text-sm text-gray-500 mt-1">
            {status === "official"
              ? "Memories are promoted here when decisions are approved"
              : status === "draft"
              ? "Draft memories are captured during runs"
              : "Archived memories are stored for audit purposes"}
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {displayedItems.map((item) => (
            <MemoryCard
              key={item.id}
              item={item}
              onPromote={() => promote.mutate(item.id)}
              onArchive={() => archive.mutate(item.id)}
              promoteLoading={promote.isPending}
              archiveLoading={archive.isPending}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function MemoryCard({
  item,
  onPromote,
  onArchive,
  promoteLoading,
  archiveLoading,
}: {
  item: MemoryItem;
  onPromote: () => void;
  onArchive: () => void;
  promoteLoading: boolean;
  archiveLoading: boolean;
}) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="bg-white border rounded-xl px-5 py-4">
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1 flex-wrap">
            {item.title && (
              <h3 className="font-medium text-gray-900 text-sm">{item.title}</h3>
            )}
            <span className="flex items-center gap-1 text-xs text-gray-500">
              <Tag className="h-3 w-3" />
              {SOURCE_TYPE_LABELS[item.source_type] ?? item.source_type}
            </span>
            <span className={cn(
              "text-xs px-1.5 py-0.5 rounded-full font-medium",
              item.memory_status === "official" ? "bg-green-100 text-green-700" :
              item.memory_status === "draft" ? "bg-gray-100 text-gray-600" :
              "bg-red-100 text-red-600"
            )}>
              {item.memory_status}
            </span>
          </div>

          <p className={cn(
            "text-sm text-gray-600 leading-relaxed",
            !expanded && "line-clamp-2"
          )}>
            {item.content}
          </p>

          {item.content.length > 180 && (
            <button
              onClick={() => setExpanded(!expanded)}
              className="text-xs text-blue-600 hover:underline mt-1"
            >
              {expanded ? "Show less" : "Show more"}
            </button>
          )}

          <div className="flex items-center gap-1 mt-2 text-xs text-gray-400">
            <Clock className="h-3 w-3" />
            {formatRelativeTime(item.created_at)}
          </div>
        </div>

        <div className="flex flex-col gap-1.5 shrink-0">
          {item.memory_status === "draft" && (
            <button
              onClick={onPromote}
              disabled={promoteLoading}
              className="flex items-center gap-1 px-2.5 py-1.5 bg-green-50 text-green-700 border border-green-200 rounded-lg text-xs hover:bg-green-100 disabled:opacity-50 transition"
            >
              <ArrowUp className="h-3 w-3" />
              Promote
            </button>
          )}
          {item.memory_status !== "archived" && (
            <button
              onClick={onArchive}
              disabled={archiveLoading}
              className="flex items-center gap-1 px-2.5 py-1.5 text-gray-500 border rounded-lg text-xs hover:bg-gray-50 disabled:opacity-50 transition"
            >
              <Archive className="h-3 w-3" />
              Archive
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
