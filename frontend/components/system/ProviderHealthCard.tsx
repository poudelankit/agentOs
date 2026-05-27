"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Activity, Zap, AlertCircle, CheckCircle2, RefreshCw, Loader2,
  Plus, ChevronDown, ChevronUp, X, Package, Download,
} from "lucide-react";
import { providers, type ModelProvider, type ProviderHealth, type ProviderModel, type DiscoveredModel } from "@/lib/api";
import { cn, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

// Common model names per provider — shown as quick-select chips
const MODEL_PRESETS: Record<string, string[]> = {
  openai:    ["gpt-4o", "gpt-4o-mini", "o1", "o3-mini", "o1-mini"],
  anthropic: ["claude-opus-4-7", "claude-sonnet-4-6", "claude-haiku-4-5-20251001"],
  gemini:    ["gemini-2.0-flash", "gemini-2.5-pro", "gemini-1.5-pro", "gemini-1.5-flash"],
  deepseek:  ["deepseek-chat", "deepseek-reasoner"],
  local:     [],
};

interface ProviderHealthCardProps {
  provider: ModelProvider;
}

export function ProviderHealthCard({ provider }: ProviderHealthCardProps) {
  const qc = useQueryClient();
  const [showModels, setShowModels] = useState(false);
  const [showAddForm, setShowAddForm] = useState(false);
  const [addForm, setAddForm] = useState({ model_name: "", display_name: "", context_window: "" });
  // Discover state
  const [discovered, setDiscovered] = useState<DiscoveredModel[] | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [isFetching, setIsFetching] = useState(false);

  // ── Health ──────────────────────────────────────────────────────────────────

  const { data: health, isLoading: healthLoading } = useQuery({
    queryKey: ["provider-health", provider.id],
    queryFn: () => providers.health(provider.id),
    refetchInterval: 60_000,
  });

  // ── Models ──────────────────────────────────────────────────────────────────

  const { data: models, isLoading: modelsLoading } = useQuery({
    queryKey: ["provider-models", provider.id],
    queryFn: () => providers.models(provider.id),
    enabled: showModels,
  });

  // ── Mutations ───────────────────────────────────────────────────────────────

  const testProvider = useMutation({
    mutationFn: () => providers.test(provider.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["provider-health", provider.id] });
      toast.success(`${provider.name} test passed`);
    },
    onError: () => toast.error(`${provider.name} test failed`),
  });

  const openCircuit = useMutation({
    mutationFn: () => providers.openCircuit(provider.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["provider-health", provider.id] });
      toast.success("Circuit opened");
    },
  });

  const closeCircuit = useMutation({
    mutationFn: () => providers.closeCircuit(provider.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["provider-health", provider.id] });
      toast.success("Circuit reset to closed");
    },
  });

  const addModel = useMutation({
    mutationFn: () =>
      providers.addModel(provider.id, {
        model_name: addForm.model_name.trim(),
        display_name: addForm.display_name.trim() || undefined,
        context_window: addForm.context_window ? Number(addForm.context_window) : undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["provider-models", provider.id] });
      setAddForm({ model_name: "", display_name: "", context_window: "" });
      setShowAddForm(false);
      toast.success("Model added");
    },
    onError: (err: unknown) => {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(msg ?? "Failed to add model");
    },
  });

  const fetchDiscovered = async () => {
    setIsFetching(true);
    setDiscovered(null);
    setSelected(new Set());
    try {
      const list = await providers.discover(provider.id);
      setDiscovered(list);
      // Pre-select all by default
      setSelected(new Set(list.map((m) => m.model_name)));
    } catch {
      toast.error("Could not fetch models from provider API");
    } finally {
      setIsFetching(false);
    }
  };

  const bulkImport = useMutation({
    mutationFn: () => {
      const toImport = (discovered ?? []).filter((m) => selected.has(m.model_name));
      return providers.bulkImport(provider.id, toImport);
    },
    onSuccess: (imported) => {
      qc.invalidateQueries({ queryKey: ["provider-models", provider.id] });
      setDiscovered(null);
      setSelected(new Set());
      toast.success(`${imported.length} model${imported.length !== 1 ? "s" : ""} imported`);
    },
    onError: () => toast.error("Failed to import models"),
  });

  const toggleSelect = (name: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(name) ? next.delete(name) : next.add(name);
      return next;
    });
  };

  // ── Derived ─────────────────────────────────────────────────────────────────

  const circuitInfo = health ? getCircuitInfo(health.circuit_state) : null;
  const presets = MODEL_PRESETS[provider.provider_type] ?? [];
  const existingModelNames = new Set(models?.map((m) => m.model_name) ?? []);
  const availablePresets = presets.filter((p) => !existingModelNames.has(p));

  const handlePresetClick = (name: string) => {
    setAddForm({ model_name: name, display_name: "", context_window: "" });
    setShowAddForm(true);
  };

  return (
    <div className={cn("bg-white border rounded-2xl overflow-hidden transition", !provider.is_active && "opacity-60")}>

      {/* ── Card body ── */}
      <div className="px-5 pt-5 pb-4">
        <div className="flex items-start justify-between mb-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-0.5 flex-wrap">
              <h3 className="font-semibold">{provider.name}</h3>
              <span className="text-xs px-2 py-0.5 bg-gray-100 text-gray-600 rounded-full font-mono shrink-0">
                {provider.provider_type}
              </span>
            </div>
            {provider.base_url && (
              <p className="text-xs text-gray-400 font-mono truncate max-w-[260px]">{provider.base_url}</p>
            )}
          </div>

          {healthLoading ? (
            <Loader2 className="h-5 w-5 text-gray-400 animate-spin shrink-0" />
          ) : circuitInfo ? (
            <div className={cn("flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold shrink-0", circuitInfo.className)}>
              {circuitInfo.icon}
              {circuitInfo.label}
            </div>
          ) : null}
        </div>

        {/* Stats */}
        {health && (
          <div className="grid grid-cols-3 gap-2 mb-4">
            <Stat label="Success" value={health.success_count} color="text-green-600" />
            <Stat label="Failures" value={health.failure_count} color="text-red-600" />
            <Stat
              label="Last success"
              value={health.last_success_at ? formatRelativeTime(health.last_success_at) : "—"}
              color="text-gray-600"
              small
            />
          </div>
        )}

        {health?.circuit_state === "open" && health.cooldown_until && (
          <div className="bg-red-50 border border-red-100 rounded-lg px-3 py-2 text-xs text-red-700 mb-3 flex items-center gap-2">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            Cooldown until {formatRelativeTime(health.cooldown_until)}
          </div>
        )}

        {/* Test / Circuit buttons */}
        <div className="flex gap-2">
          <button
            onClick={() => testProvider.mutate()}
            disabled={testProvider.isPending}
            className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 border rounded-lg text-xs font-medium hover:bg-gray-50 transition"
          >
            {testProvider.isPending
              ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
              : <Zap className="h-3.5 w-3.5" />}
            Test
          </button>

          {health?.circuit_state !== "open" ? (
            <button
              onClick={() => openCircuit.mutate()}
              disabled={openCircuit.isPending}
              className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 border border-amber-200 text-amber-700 rounded-lg text-xs font-medium hover:bg-amber-50 transition"
            >
              <AlertCircle className="h-3.5 w-3.5" />
              Open circuit
            </button>
          ) : (
            <button
              onClick={() => closeCircuit.mutate()}
              disabled={closeCircuit.isPending}
              className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 border border-green-200 text-green-700 rounded-lg text-xs font-medium hover:bg-green-50 transition"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reset circuit
            </button>
          )}
        </div>
      </div>

      {/* ── Models accordion ── */}
      <div className="border-t">
        <button
          type="button"
          onClick={() => setShowModels((v) => !v)}
          className="w-full flex items-center justify-between px-5 py-3 text-sm text-gray-600 hover:bg-gray-50 transition"
        >
          <span className="flex items-center gap-2 font-medium">
            <Package className="h-4 w-4 text-gray-400" />
            Models
            {models !== undefined && (
              <span className="px-1.5 py-0.5 text-xs bg-gray-100 text-gray-600 rounded-full font-mono leading-none">
                {models.length}
              </span>
            )}
          </span>
          {showModels
            ? <ChevronUp className="h-4 w-4 text-gray-400" />
            : <ChevronDown className="h-4 w-4 text-gray-400" />}
        </button>

        {showModels && (
          <div className="px-5 pb-5 space-y-4 border-t bg-gray-50/50">

            {/* Existing model chips */}
            <div className="pt-3">
              {modelsLoading ? (
                <div className="flex items-center gap-2 text-xs text-gray-400">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Loading…
                </div>
              ) : models && models.length > 0 ? (
                <div className="flex flex-wrap gap-2">
                  {models.map((m) => <ModelChip key={m.id} model={m} />)}
                </div>
              ) : (
                <p className="text-xs text-gray-400">No models added yet.</p>
              )}
            </div>

            {/* Quick-add preset chips (only show ones not yet added) */}
            {availablePresets.length > 0 && !showAddForm && (
              <div>
                <p className="text-xs font-semibold text-gray-500 mb-2">Quick add:</p>
                <div className="flex flex-wrap gap-1.5">
                  {availablePresets.map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => handlePresetClick(preset)}
                      className="px-2.5 py-1 text-xs bg-white hover:bg-blue-50 hover:text-blue-700 border border-gray-200 hover:border-blue-200 rounded-lg font-mono transition"
                    >
                      + {preset}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* ── Auto-discover from API ── */}
            {!showAddForm && discovered === null && (
              <button
                type="button"
                onClick={fetchDiscovered}
                disabled={isFetching}
                className="flex items-center gap-1.5 text-xs font-medium text-violet-600 hover:text-violet-700 transition disabled:opacity-50"
              >
                {isFetching
                  ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  : <Download className="h-3.5 w-3.5" />}
                {isFetching ? "Fetching from API…" : "Fetch available models from API"}
              </button>
            )}

            {/* Discovered model list with checkboxes */}
            {discovered !== null && (
              <div className="bg-white border rounded-xl overflow-hidden">
                <div className="flex items-center justify-between px-3 py-2.5 border-b bg-gray-50">
                  <p className="text-xs font-semibold text-gray-700">
                    {discovered.length === 0
                      ? "All available models already added"
                      : `${discovered.length} new model${discovered.length !== 1 ? "s" : ""} found`}
                  </p>
                  <div className="flex items-center gap-2">
                    {discovered.length > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          setSelected(
                            selected.size === discovered.length
                              ? new Set()
                              : new Set(discovered.map((m) => m.model_name))
                          )
                        }
                        className="text-xs text-blue-600 hover:underline"
                      >
                        {selected.size === discovered.length ? "Deselect all" : "Select all"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => { setDiscovered(null); setSelected(new Set()); }}
                      className="p-0.5 rounded hover:bg-gray-200 text-gray-400 transition"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {discovered.length > 0 && (
                  <>
                    <div className="max-h-52 overflow-y-auto divide-y">
                      {discovered.map((m) => (
                        <label
                          key={m.model_name}
                          className="flex items-center gap-3 px-3 py-2 hover:bg-gray-50 cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={selected.has(m.model_name)}
                            onChange={() => toggleSelect(m.model_name)}
                            className="rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                          />
                          <div className="min-w-0 flex-1">
                            <span className="text-xs font-mono text-gray-700">{m.model_name}</span>
                            {m.display_name && m.display_name !== m.model_name && (
                              <span className="text-xs text-gray-400 ml-1.5">{m.display_name}</span>
                            )}
                          </div>
                          {m.context_window && (
                            <span className="text-[10px] text-gray-400 shrink-0">
                              {m.context_window >= 1000
                                ? `${(m.context_window / 1000).toFixed(0)}k`
                                : m.context_window}
                            </span>
                          )}
                        </label>
                      ))}
                    </div>
                    <div className="px-3 py-2.5 border-t bg-gray-50">
                      <button
                        type="button"
                        onClick={() => bulkImport.mutate()}
                        disabled={selected.size === 0 || bulkImport.isPending}
                        className="w-full flex items-center justify-center gap-1.5 py-1.5 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 transition"
                      >
                        {bulkImport.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                        {bulkImport.isPending
                          ? "Importing…"
                          : `Import ${selected.size} selected`}
                      </button>
                    </div>
                  </>
                )}
              </div>
            )}

            {/* Custom model name toggle */}
            {!showAddForm && discovered === null && (
              <button
                type="button"
                onClick={() => setShowAddForm(true)}
                className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-700 font-medium transition"
              >
                <Plus className="h-3.5 w-3.5" />
                {availablePresets.length > 0 ? "Custom model name…" : "Add model manually"}
              </button>
            )}

            {/* Inline add-model form */}
            {showAddForm && (
              <div className="bg-white border rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-semibold text-gray-700">Add model</p>
                  <button
                    type="button"
                    onClick={() => {
                      setShowAddForm(false);
                      setAddForm({ model_name: "", display_name: "", context_window: "" });
                    }}
                    className="p-0.5 rounded hover:bg-gray-100 text-gray-400 transition"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">
                    Model name <span className="text-red-500">*</span>
                  </label>
                  <input
                    className="w-full border rounded-lg px-3 py-2 text-xs font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
                    placeholder={
                      provider.provider_type === "deepseek" ? "deepseek-chat" :
                      provider.provider_type === "openai"   ? "gpt-4o" :
                      provider.provider_type === "anthropic"? "claude-sonnet-4-6" :
                      provider.provider_type === "gemini"   ? "gemini-2.0-flash" :
                      "model-name-here"
                    }
                    value={addForm.model_name}
                    onChange={(e) => setAddForm({ ...addForm, model_name: e.target.value })}
                    autoFocus
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">Display name</label>
                    <input
                      className="w-full border rounded-lg px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                      placeholder="e.g. DeepSeek Chat"
                      value={addForm.display_name}
                      onChange={(e) => setAddForm({ ...addForm, display_name: e.target.value })}
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">Context window</label>
                    <input
                      type="number"
                      className="w-full border rounded-lg px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500 [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                      placeholder="e.g. 64000"
                      value={addForm.context_window}
                      onChange={(e) => setAddForm({ ...addForm, context_window: e.target.value })}
                    />
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => addModel.mutate()}
                  disabled={!addForm.model_name.trim() || addModel.isPending}
                  className="w-full flex items-center justify-center gap-1.5 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 transition"
                >
                  {addModel.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  {addModel.isPending ? "Adding…" : "Add model"}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Sub-components ────────────────────────────────────────────────────────────

function ModelChip({ model }: { model: ProviderModel }) {
  return (
    <div className="flex items-center gap-1.5 pl-2.5 pr-2.5 py-1 bg-white rounded-lg border border-gray-200 text-xs">
      <span className="font-mono text-gray-700">{model.model_name}</span>
      {model.display_name && model.display_name !== model.model_name && (
        <span className="text-gray-400">· {model.display_name}</span>
      )}
      {model.context_window && (
        <span className="text-gray-400 text-[10px]">
          {model.context_window >= 1000
            ? `${(model.context_window / 1000).toFixed(0)}k ctx`
            : `${model.context_window} ctx`}
        </span>
      )}
    </div>
  );
}

function Stat({ label, value, color, small }: {
  label: string; value: string | number; color: string; small?: boolean;
}) {
  return (
    <div className="bg-gray-50 rounded-xl p-2.5">
      <p className="text-xs text-gray-500 mb-0.5">{label}</p>
      <p className={cn("font-bold", small ? "text-sm" : "text-xl", color)}>{value}</p>
    </div>
  );
}

function getCircuitInfo(state: ProviderHealth["circuit_state"]) {
  switch (state) {
    case "closed":
      return { label: "Healthy", className: "bg-green-100 text-green-700", icon: <CheckCircle2 className="h-3.5 w-3.5" /> };
    case "half_open":
      return { label: "Testing", className: "bg-amber-100 text-amber-700", icon: <Activity className="h-3.5 w-3.5 animate-pulse" /> };
    case "open":
      return { label: "Circuit open", className: "bg-red-100 text-red-700", icon: <AlertCircle className="h-3.5 w-3.5" /> };
  }
}
