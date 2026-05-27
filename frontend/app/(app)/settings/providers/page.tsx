"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Plus, Settings, Database, X, Loader2, Info,
  ChevronDown, ChevronUp, Cpu, Sparkles, Bot, Server, Zap,
} from "lucide-react";
import { providers, type ModelProvider } from "@/lib/api";
import { ProviderHealthCard } from "@/components/system/ProviderHealthCard";
import { cn } from "@/lib/utils";
import { toast } from "sonner";

const PROVIDER_TYPES = ["openai", "anthropic", "gemini", "deepseek", "local"] as const;

const PROVIDER_META: Record<string, {
  base_url: string;
  note: string;
  icon: React.ReactNode;
  color: string;
  placeholder: string;
}> = {
  openai: {
    base_url: "https://api.openai.com/v1",
    note: "Supports GPT-4o, o1, o3-mini and all OpenAI models.",
    icon: <Sparkles className="h-5 w-5" />,
    color: "border-emerald-300 bg-emerald-50 text-emerald-700",
    placeholder: "sk-proj-...",
  },
  anthropic: {
    base_url: "https://api.anthropic.com",
    note: "Supports Claude Opus 4, Sonnet 4, Haiku 4.",
    icon: <Bot className="h-5 w-5" />,
    color: "border-orange-300 bg-orange-50 text-orange-700",
    placeholder: "sk-ant-...",
  },
  gemini: {
    base_url: "https://generativelanguage.googleapis.com",
    note: "Google Gemini 2.0 Flash, 2.5 Pro and 1.5 series.",
    icon: <Cpu className="h-5 w-5" />,
    color: "border-blue-300 bg-blue-50 text-blue-700",
    placeholder: "AIza...",
  },
  deepseek: {
    base_url: "https://api.deepseek.com/v1",
    note: "DeepSeek Chat and Reasoner (R1). Uses OpenAI-compatible API.",
    icon: <Zap className="h-5 w-5" />,
    color: "border-violet-300 bg-violet-50 text-violet-700",
    placeholder: "sk-...",
  },
  local: {
    base_url: "http://localhost:11434",
    note: "OpenAI-compatible local server — Ollama, LM Studio, etc.",
    icon: <Server className="h-5 w-5" />,
    color: "border-gray-300 bg-gray-50 text-gray-700",
    placeholder: "not-required (or any string)",
  },
};

interface ProviderFormData {
  name: string;
  provider_type: typeof PROVIDER_TYPES[number];
  base_url: string;
  secret_ref: string;
  retry_policy: { max_attempts: number; initial_delay: number };
  circuit_breaker_policy: { failure_threshold: number; cooldown_seconds: number };
}

const DEFAULT_FORM: ProviderFormData = {
  name: "",
  provider_type: "openai",
  base_url: PROVIDER_META.openai.base_url,
  secret_ref: "",
  retry_policy: { max_attempts: 3, initial_delay: 1 },
  circuit_breaker_policy: { failure_threshold: 5, cooldown_seconds: 60 },
};

export default function ProvidersPage() {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState<ProviderFormData>(DEFAULT_FORM);
  const [showAdvanced, setShowAdvanced] = useState(false);

  const { data: allProviders, isLoading } = useQuery({
    queryKey: ["providers"],
    queryFn: providers.list,
  });

  const create = useMutation({
    mutationFn: () => providers.create(form),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["providers"] });
      setShowCreate(false);
      setForm(DEFAULT_FORM);
      setShowAdvanced(false);
      toast.success("Provider added");
    },
    onError: (err: unknown) => {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(msg ?? "Failed to add provider");
    },
  });

  const setProviderType = (type: typeof PROVIDER_TYPES[number]) => {
    setForm({ ...form, provider_type: type, base_url: PROVIDER_META[type].base_url });
  };

  const closeModal = () => { setShowCreate(false); setForm(DEFAULT_FORM); setShowAdvanced(false); };

  const meta = PROVIDER_META[form.provider_type];
  const canSubmit = form.name.trim() && form.secret_ref.trim() && !create.isPending;

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b px-8 py-4">
        <div className="flex items-center gap-3 mb-1">
          <Link href="/projects" className="text-gray-400 hover:text-gray-700 transition">
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <h1 className="text-xl font-bold">Model Providers</h1>
        </div>
        <p className="text-sm text-gray-500 ml-8">
          Configure AI provider connections, circuit breakers, and retry policies
        </p>
      </header>

      <main className="max-w-5xl mx-auto px-8 py-8">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-2">
            <Settings className="h-5 w-5 text-gray-500" />
            <h2 className="font-semibold">
              {allProviders?.length ?? 0} provider{allProviders?.length !== 1 ? "s" : ""}
            </h2>
          </div>
          <button
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
          >
            <Plus className="h-4 w-4" />
            Add provider
          </button>
        </div>

        {isLoading ? (
          <div className="grid md:grid-cols-2 gap-4">
            {[1, 2].map((i) => <div key={i} className="h-40 bg-white rounded-2xl border animate-pulse" />)}
          </div>
        ) : !allProviders?.length ? (
          <div className="text-center py-20 bg-white rounded-2xl border">
            <Database className="h-12 w-12 mx-auto mb-4 text-gray-200" />
            <p className="font-medium text-gray-700">No providers configured</p>
            <p className="text-sm text-gray-500 mt-1">Add an AI provider to start running agents</p>
            <button
              onClick={() => setShowCreate(true)}
              className="mt-6 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
            >
              Add first provider
            </button>
          </div>
        ) : (
          <div className="grid md:grid-cols-2 gap-4">
            {allProviders.map((p) => (
              <ProviderHealthCard key={p.id} provider={p} />
            ))}
          </div>
        )}
      </main>

      {/* ── Add provider modal ── */}
      {showCreate && (
        <div className="fixed inset-0 bg-black/50 flex items-start justify-center z-50 p-4 pt-16 overflow-y-auto">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-[480px] mb-8">

            {/* Header */}
            <div className="flex items-center justify-between px-6 py-5 border-b">
              <h2 className="text-lg font-bold">Add provider</h2>
              <button
                onClick={closeModal}
                className="p-1.5 rounded-lg hover:bg-gray-100 text-gray-400 transition"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="px-6 py-5 space-y-6">

              {/* ── Provider type cards ── */}
              <div>
                <label className="block text-sm font-semibold text-gray-700 mb-3">
                  Provider type
                </label>
                {/* 3-column grid; last item (local) spans full width on its own row */}
                <div className="grid grid-cols-3 gap-2">
                  {PROVIDER_TYPES.map((type) => {
                    const m = PROVIDER_META[type];
                    const selected = form.provider_type === type;
                    return (
                      <button
                        key={type}
                        type="button"
                        onClick={() => setProviderType(type)}
                        className={cn(
                          "flex flex-col items-center gap-1.5 px-3 py-3 rounded-xl border-2 transition",
                          type === "local" && "col-span-3",  // local spans full row
                          selected
                            ? `${m.color} border-current`
                            : "border-gray-200 hover:border-gray-300 text-gray-600 bg-white hover:bg-gray-50",
                          type === "local" && selected ? m.color : "",
                          type === "local" && !selected ? "flex-row justify-center gap-2" : ""
                        )}
                      >
                        <span className={cn("shrink-0", selected ? "" : "opacity-40", type === "local" ? "" : "")}>
                          {m.icon}
                        </span>
                        <span className="text-xs font-semibold capitalize">{type}</span>
                      </button>
                    );
                  })}
                </div>
                <p className="flex items-start gap-1.5 text-xs text-gray-500 mt-2.5 leading-relaxed">
                  <Info className="h-3.5 w-3.5 mt-0.5 shrink-0 text-gray-400" />
                  {meta.note}
                </p>
              </div>

              {/* ── Display name ── */}
              <div>
                <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                  Display name <span className="text-red-500">*</span>
                </label>
                <input
                  className="w-full border rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition"
                  placeholder={`e.g. Production ${form.provider_type === "local" ? "Ollama" : form.provider_type.charAt(0).toUpperCase() + form.provider_type.slice(1)}`}
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  autoFocus
                />
              </div>

              {/* ── Base URL ── */}
              <div>
                <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                  Base URL
                </label>
                <input
                  className="w-full border rounded-xl px-4 py-2.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition bg-gray-50"
                  value={form.base_url}
                  onChange={(e) => setForm({ ...form, base_url: e.target.value })}
                />
              </div>

              {/* ── API key ── */}
              <div>
                <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                  API key / Secret reference <span className="text-red-500">*</span>
                </label>
                <input
                  type="password"
                  className="w-full border rounded-xl px-4 py-2.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition"
                  placeholder={meta.placeholder}
                  value={form.secret_ref}
                  onChange={(e) => setForm({ ...form, secret_ref: e.target.value })}
                />
                <p className="text-xs text-gray-400 mt-1.5 leading-relaxed">
                  Paste your API key directly, or prefix with{" "}
                  <code className="bg-gray-100 px-1.5 py-0.5 rounded text-xs font-mono">env:</code>
                  {" "}(e.g.{" "}
                  <code className="bg-gray-100 px-1.5 py-0.5 rounded text-xs font-mono">env:DEEPSEEK_API_KEY</code>
                  {") "}to read from an environment variable at runtime.
                </p>
              </div>

              {/* ── Advanced settings (collapsed by default) ── */}
              <div className="border rounded-xl overflow-hidden">
                <button
                  type="button"
                  onClick={() => setShowAdvanced((v) => !v)}
                  className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-gray-600 hover:bg-gray-50 transition"
                >
                  <span>Advanced settings</span>
                  {showAdvanced
                    ? <ChevronUp className="h-4 w-4 text-gray-400" />
                    : <ChevronDown className="h-4 w-4 text-gray-400" />}
                </button>

                {showAdvanced && (
                  <div className="px-4 pb-4 pt-1 space-y-5 border-t bg-gray-50">
                    {/* Retry policy */}
                    <div>
                      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                        Retry policy
                      </p>
                      <div className="grid grid-cols-2 gap-3">
                        <label className="block">
                          <span className="text-xs text-gray-500 mb-1.5 block">Max attempts</span>
                          <input
                            type="number"
                            min={1}
                            max={10}
                            className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            value={form.retry_policy.max_attempts}
                            onChange={(e) => setForm({ ...form, retry_policy: { ...form.retry_policy, max_attempts: Number(e.target.value) } })}
                          />
                        </label>
                        <label className="block">
                          <span className="text-xs text-gray-500 mb-1.5 block">Initial delay (s)</span>
                          <input
                            type="number"
                            min={0.1}
                            step={0.1}
                            className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            value={form.retry_policy.initial_delay}
                            onChange={(e) => setForm({ ...form, retry_policy: { ...form.retry_policy, initial_delay: Number(e.target.value) } })}
                          />
                        </label>
                      </div>
                    </div>

                    {/* Circuit breaker */}
                    <div>
                      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                        Circuit breaker
                      </p>
                      <div className="grid grid-cols-2 gap-3">
                        <label className="block">
                          <span className="text-xs text-gray-500 mb-1.5 block">Failure threshold</span>
                          <input
                            type="number"
                            min={1}
                            className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            value={form.circuit_breaker_policy.failure_threshold}
                            onChange={(e) => setForm({ ...form, circuit_breaker_policy: { ...form.circuit_breaker_policy, failure_threshold: Number(e.target.value) } })}
                          />
                        </label>
                        <label className="block">
                          <span className="text-xs text-gray-500 mb-1.5 block">Cooldown (s)</span>
                          <input
                            type="number"
                            min={10}
                            className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            value={form.circuit_breaker_policy.cooldown_seconds}
                            onChange={(e) => setForm({ ...form, circuit_breaker_policy: { ...form.circuit_breaker_policy, cooldown_seconds: Number(e.target.value) } })}
                          />
                        </label>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Footer */}
            <div className="px-6 pb-6 flex gap-3">
              <button
                onClick={closeModal}
                className="flex-1 px-4 py-2.5 border rounded-xl text-sm hover:bg-gray-50 transition"
              >
                Cancel
              </button>
              <button
                onClick={() => create.mutate()}
                disabled={!canSubmit}
                className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold hover:bg-blue-700 disabled:opacity-50 transition"
              >
                {create.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                {create.isPending ? "Adding…" : "Add provider"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
