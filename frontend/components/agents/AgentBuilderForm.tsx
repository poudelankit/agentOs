"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { X, Loader2, Bot, Info, ChevronRight } from "lucide-react";
import { agents, providers, type Agent } from "@/lib/api";
import { cn } from "@/lib/utils";
import { toast } from "sonner";

interface AgentBuilderFormProps {
  projectId: string;
  existing?: Agent;
  onClose: () => void;
}

const AUTHORITY_LEVELS = [
  { value: "worker", label: "Worker", description: "Executes specific tasks, no final decision authority" },
  { value: "reviewer", label: "Reviewer", description: "Reviews outputs, can request revisions" },
  { value: "super", label: "Supervisor", description: "Plans and delegates, may make final decisions" },
] as const;

const MEMORY_LEVELS = [
  { value: "none", label: "No memory access" },
  { value: "read", label: "Read only" },
  { value: "read_write", label: "Read & write" },
  { value: "full", label: "Full access" },
] as const;

const COMMON_TOOLS = [
  "web_search", "read_file", "write_file", "execute_code",
  "database_query", "send_email", "create_document", "api_call",
];

export function AgentBuilderForm({ projectId, existing, onClose }: AgentBuilderFormProps) {
  const qc = useQueryClient();
  const isEdit = !!existing;

  const [form, setForm] = useState({
    name: existing?.name ?? "",
    role: existing?.role ?? "",
    authority_level: (existing?.authority_level ?? "worker") as "worker" | "reviewer" | "super",
    model_id: existing?.model_id ?? "",
    system_prompt: existing?.system_prompt ?? "",
    tools_allowed: existing?.tools_allowed ?? [] as string[],
    memory_access_level: existing?.memory_access_level ?? "read",
    can_make_final_decision: existing?.can_make_final_decision ?? false,
    change_reason: "",
  });

  // Track selected provider separately (not sent to backend)
  const [selectedProviderId, setSelectedProviderId] = useState<string>(() => {
    // On edit, we don't know which provider the existing model_id belongs to yet.
    // We'll resolve it after providers + models load.
    return "";
  });

  const { data: allProviders } = useQuery({
    queryKey: ["providers"],
    queryFn: providers.list,
  });

  // Load models for the selected provider
  const { data: providerModels, isLoading: modelsLoading } = useQuery({
    queryKey: ["provider-models", selectedProviderId],
    queryFn: () => providers.models(selectedProviderId),
    enabled: !!selectedProviderId,
  });

  const save = useMutation({
    mutationFn: () =>
      isEdit
        ? agents.update(existing!.id, form)
        : agents.create(projectId, form),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["agents", projectId] });
      toast.success(isEdit ? "Agent updated" : "Agent created");
      onClose();
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(typeof msg === "string" ? msg : "Failed to save agent");
    },
  });

  const canSave = !!(form.name && form.role && form.model_id);

  const toggleTool = (tool: string) => {
    setForm((f) => ({
      ...f,
      tools_allowed: f.tools_allowed.includes(tool)
        ? f.tools_allowed.filter((t) => t !== tool)
        : [...f.tools_allowed, tool],
    }));
  };

  const promptChanged = isEdit && form.system_prompt !== existing?.system_prompt;
  const hasProviders = (allProviders ?? []).length > 0;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="sticky top-0 bg-white border-b px-8 py-5 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Bot className="h-5 w-5 text-blue-600" />
            <h2 className="text-xl font-bold">{isEdit ? "Edit agent" : "New agent"}</h2>
          </div>
          <button onClick={onClose} className="p-2 rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-700 transition">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="px-8 py-6 space-y-6">
          {/* Name + Role */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium mb-1.5">Agent name *</label>
              <input
                className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="e.g. Backend Architect"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1.5">Role description *</label>
              <input
                className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="e.g. Designs system architecture"
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
              />
            </div>
          </div>

          {/* Authority level */}
          <div>
            <label className="block text-sm font-medium mb-2">Authority level *</label>
            <div className="grid grid-cols-3 gap-3">
              {AUTHORITY_LEVELS.map((level) => (
                <button
                  key={level.value}
                  type="button"
                  onClick={() => setForm({ ...form, authority_level: level.value })}
                  className={cn(
                    "text-left p-3 rounded-xl border-2 transition",
                    form.authority_level === level.value
                      ? "border-blue-500 bg-blue-50"
                      : "border-gray-200 hover:border-gray-300"
                  )}
                >
                  <p className="font-semibold text-sm">{level.label}</p>
                  <p className="text-xs text-gray-500 mt-1 leading-tight">{level.description}</p>
                </button>
              ))}
            </div>
          </div>

          {/* Model selector — two-level: provider → model */}
          <div>
            <label className="block text-sm font-medium mb-1.5">
              Model <span className="text-red-500">*</span>
            </label>
            {!hasProviders ? (
              <div className="flex items-center gap-2 text-sm text-amber-600 bg-amber-50 border border-amber-200 rounded-lg px-4 py-3">
                <Info className="h-4 w-4 shrink-0" />
                <span>
                  No providers configured yet.{" "}
                  <a href="/settings/providers" className="underline font-medium">
                    Add one in Settings → Providers
                  </a>{" "}
                  first.
                </span>
              </div>
            ) : (
              <div className="flex items-stretch gap-2">
                {/* Step 1: Provider */}
                <div className="flex-1">
                  <p className="text-xs text-gray-500 mb-1">Provider</p>
                  <select
                    className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    value={selectedProviderId}
                    onChange={(e) => {
                      setSelectedProviderId(e.target.value);
                      setForm((f) => ({ ...f, model_id: "" })); // reset model on provider change
                    }}
                  >
                    <option value="">Select provider…</option>
                    {(allProviders ?? []).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.provider_type})
                      </option>
                    ))}
                  </select>
                </div>

                {/* Arrow */}
                <div className="flex items-end pb-2.5">
                  <ChevronRight className="h-4 w-4 text-gray-300" />
                </div>

                {/* Step 2: Model */}
                <div className="flex-1">
                  <p className="text-xs text-gray-500 mb-1">Model</p>
                  <select
                    className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-gray-50 disabled:text-gray-400"
                    value={form.model_id}
                    disabled={!selectedProviderId || modelsLoading}
                    onChange={(e) => setForm({ ...form, model_id: e.target.value })}
                  >
                    <option value="">
                      {!selectedProviderId
                        ? "Pick a provider first"
                        : modelsLoading
                        ? "Loading…"
                        : (providerModels ?? []).length === 0
                        ? "No models — add one in Settings"
                        : "Select model…"}
                    </option>
                    {(providerModels ?? []).map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.display_name ?? m.model_name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            {/* Show currently selected model on edit */}
            {isEdit && existing?.model_id && !selectedProviderId && (
              <p className="text-xs text-gray-400 mt-1.5">
                Current model ID: {existing.model_id} — select a provider above to change it
              </p>
            )}
            {/* Required field reminder */}
            {!form.model_id && hasProviders && selectedProviderId && (providerModels ?? []).length > 0 && (
              <p className="text-xs text-red-500 mt-1.5 flex items-center gap-1">
                <Info className="h-3 w-3" /> Please select a model to continue
              </p>
            )}
          </div>

          {/* System prompt */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block text-sm font-medium">System prompt</label>
              {isEdit && (
                <span className="text-xs text-gray-400">
                  v{existing?.version}{promptChanged && " · unsaved changes"}
                </span>
              )}
            </div>
            <textarea
              className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
              rows={8}
              placeholder={`You are a ${form.authority_level} agent responsible for ${form.role || "completing assigned tasks"}.\n\nYou follow the project's established patterns and decisions. You communicate clearly, flag blockers early, and produce structured outputs.`}
              value={form.system_prompt}
              onChange={(e) => setForm({ ...form, system_prompt: e.target.value })}
            />
            {isEdit && promptChanged && (
              <div className="mt-2">
                <input
                  className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Reason for prompt change (optional, for audit trail)"
                  value={form.change_reason}
                  onChange={(e) => setForm({ ...form, change_reason: e.target.value })}
                />
              </div>
            )}
          </div>

          {/* Tools */}
          <div>
            <label className="block text-sm font-medium mb-2">Allowed tools</label>
            <div className="flex flex-wrap gap-2">
              {COMMON_TOOLS.map((tool) => (
                <button
                  key={tool}
                  type="button"
                  onClick={() => toggleTool(tool)}
                  className={cn(
                    "px-3 py-1.5 rounded-lg text-xs font-medium border transition",
                    form.tools_allowed.includes(tool)
                      ? "border-blue-500 bg-blue-50 text-blue-700"
                      : "border-gray-200 text-gray-600 hover:border-gray-300"
                  )}
                >
                  {tool}
                </button>
              ))}
            </div>
          </div>

          {/* Memory + Final decision */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium mb-1.5">Memory access</label>
              <select
                className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={form.memory_access_level}
                onChange={(e) => setForm({ ...form, memory_access_level: e.target.value })}
              >
                {MEMORY_LEVELS.map((l) => (
                  <option key={l.value} value={l.value}>{l.label}</option>
                ))}
              </select>
            </div>
            <div className="flex items-end">
              <label className="flex items-center gap-3 cursor-pointer pb-2.5">
                <div
                  className={cn(
                    "relative w-10 h-6 rounded-full transition cursor-pointer",
                    form.can_make_final_decision ? "bg-blue-600" : "bg-gray-300"
                  )}
                  onClick={() => setForm({ ...form, can_make_final_decision: !form.can_make_final_decision })}
                >
                  <span className={cn(
                    "absolute top-1 left-1 w-4 h-4 bg-white rounded-full shadow transition-transform",
                    form.can_make_final_decision && "translate-x-4"
                  )} />
                </div>
                <span className="text-sm font-medium">Can make final decisions</span>
              </label>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="sticky bottom-0 bg-white border-t px-8 py-4 flex gap-3">
          <button
            onClick={onClose}
            className="flex-1 px-4 py-2.5 border rounded-lg text-sm hover:bg-gray-50 transition"
          >
            Cancel
          </button>
          <button
            onClick={() => save.mutate()}
            disabled={!canSave || save.isPending}
            title={!canSave ? "Name, role, and model are required" : undefined}
            className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 transition"
          >
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            {save.isPending ? "Saving…" : isEdit ? "Save changes" : "Create agent"}
          </button>
        </div>
      </div>
    </div>
  );
}
