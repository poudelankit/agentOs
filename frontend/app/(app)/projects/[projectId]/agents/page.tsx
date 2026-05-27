"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Bot, Plus, Settings, Trash2, GitBranch,
  ChevronDown, ChevronUp, Shield,
} from "lucide-react";
import { agents, type Agent } from "@/lib/api";
import { cn, formatRelativeTime } from "@/lib/utils";
import { AgentBuilderForm } from "@/components/agents/AgentBuilderForm";
import { toast } from "sonner";

export default function AgentsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [editAgent, setEditAgent] = useState<Agent | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const { data: projectAgents, isLoading } = useQuery({
    queryKey: ["agents", projectId],
    queryFn: () => agents.list(projectId),
  });

  const deleteAgent = useMutation({
    mutationFn: (id: string) =>
      fetch(`/api/agents/${id}`, { method: "DELETE", headers: { Authorization: `Bearer ${localStorage.getItem("access_token")}` } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["agents", projectId] });
      toast.success("Agent deleted");
    },
    onError: () => toast.error("Failed to delete agent"),
  });

  const authorityColors: Record<string, string> = {
    super: "bg-purple-50 text-purple-700 border-purple-200",
    reviewer: "bg-blue-50 text-blue-700 border-blue-200",
    worker: "bg-gray-50 text-gray-700 border-gray-200",
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b px-8 py-4">
        <div className="flex items-center gap-3 mb-1">
          <Link href={`/projects/${projectId}`} className="text-gray-400 hover:text-gray-700 transition">
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <h1 className="text-xl font-bold">Agents</h1>
        </div>
        <p className="text-sm text-gray-500 ml-8">Manage your project's AI agents and their capabilities</p>
      </header>

      <main className="max-w-4xl mx-auto px-8 py-8">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h2 className="font-semibold text-gray-900">
              {projectAgents?.length ?? 0} agent{projectAgents?.length !== 1 ? "s" : ""}
            </h2>
            <p className="text-sm text-gray-500">Configure authority levels, prompts, and tool permissions</p>
          </div>
          <button
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
          >
            <Plus className="h-4 w-4" />
            Add agent
          </button>
        </div>

        {/* Authority guide */}
        <div className="bg-blue-50 border border-blue-100 rounded-xl px-5 py-4 mb-6">
          <p className="text-sm font-semibold text-blue-900 mb-2 flex items-center gap-1.5">
            <Shield className="h-4 w-4" /> Authority level guide
          </p>
          <div className="grid grid-cols-3 gap-3 text-xs">
            <div className="bg-white rounded-lg p-3 border border-blue-100">
              <span className="font-semibold text-purple-700">Supervisor</span>
              <p className="text-gray-600 mt-1">Plans, delegates, and may approve final decisions. One per project recommended.</p>
            </div>
            <div className="bg-white rounded-lg p-3 border border-blue-100">
              <span className="font-semibold text-blue-700">Reviewer</span>
              <p className="text-gray-600 mt-1">Audits outputs, requests revisions. Quality gate before delivery.</p>
            </div>
            <div className="bg-white rounded-lg p-3 border border-blue-100">
              <span className="font-semibold text-gray-700">Worker</span>
              <p className="text-gray-600 mt-1">Executes assigned tasks. Specialized by domain or skill.</p>
            </div>
          </div>
        </div>

        {isLoading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-20 bg-white rounded-xl border animate-pulse" />
            ))}
          </div>
        ) : !projectAgents?.length ? (
          <div className="text-center py-20 bg-white rounded-2xl border">
            <Bot className="h-12 w-12 mx-auto mb-4 text-gray-200" />
            <p className="font-medium text-gray-700">No agents yet</p>
            <p className="text-sm text-gray-500 mt-1">Add your first agent to start building your AI team</p>
            <button
              onClick={() => setShowCreate(true)}
              className="mt-6 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
            >
              Add first agent
            </button>
          </div>
        ) : (
          <div className="space-y-3">
            {projectAgents.map((agent) => (
              <div key={agent.id} className="bg-white border rounded-xl overflow-hidden">
                <div className="px-6 py-4 flex items-start gap-4">
                  <div className="p-2 bg-blue-50 rounded-lg shrink-0">
                    <Bot className="h-5 w-5 text-blue-600" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1 flex-wrap">
                      <h3 className="font-semibold">{agent.name}</h3>
                      <span className={cn("text-xs px-2 py-0.5 rounded-full border font-medium", authorityColors[agent.authority_level])}>
                        {agent.authority_level}
                      </span>
                      {agent.can_make_final_decision && (
                        <span className="text-xs px-2 py-0.5 rounded-full bg-amber-50 text-amber-700 border border-amber-200 font-medium">
                          final decider
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-gray-500 line-clamp-1">{agent.role}</p>
                    <div className="flex items-center gap-3 mt-1.5 text-xs text-gray-400">
                      <span className="flex items-center gap-1">
                        <GitBranch className="h-3 w-3" /> v{agent.version}
                      </span>
                      <span>{agent.tools_allowed?.length ?? 0} tools</span>
                      <span>memory: {agent.memory_access_level}</span>
                      <span>created {formatRelativeTime(agent.created_at)}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      onClick={() => setExpandedId(expandedId === agent.id ? null : agent.id)}
                      className="p-2 rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-700 transition"
                    >
                      {expandedId === agent.id ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                    </button>
                    <button
                      onClick={() => setEditAgent(agent)}
                      className="p-2 rounded-lg hover:bg-blue-50 text-gray-400 hover:text-blue-600 transition"
                    >
                      <Settings className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() => {
                        if (confirm(`Delete ${agent.name}?`)) deleteAgent.mutate(agent.id);
                      }}
                      className="p-2 rounded-lg hover:bg-red-50 text-gray-400 hover:text-red-600 transition"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>

                {expandedId === agent.id && (
                  <div className="border-t bg-gray-50 px-6 py-4 space-y-3">
                    {agent.tools_allowed?.length > 0 && (
                      <div>
                        <p className="text-xs font-semibold text-gray-500 uppercase mb-1.5">Allowed tools</p>
                        <div className="flex flex-wrap gap-1.5">
                          {agent.tools_allowed.map((tool) => (
                            <span key={tool} className="text-xs px-2 py-0.5 bg-white rounded-full border font-mono">
                              {tool}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                    {agent.system_prompt && (
                      <div>
                        <p className="text-xs font-semibold text-gray-500 uppercase mb-1.5">System prompt preview</p>
                        <pre className="text-xs text-gray-600 whitespace-pre-wrap line-clamp-4 font-mono bg-white rounded-lg p-3 border">
                          {agent.system_prompt}
                        </pre>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </main>

      {(showCreate || editAgent) && (
        <AgentBuilderForm
          projectId={projectId}
          existing={editAgent ?? undefined}
          onClose={() => { setShowCreate(false); setEditAgent(null); }}
        />
      )}
    </div>
  );
}
