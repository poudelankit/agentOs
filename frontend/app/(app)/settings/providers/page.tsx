"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Plus, Settings, Database, X, Loader2, Info,
} from "lucide-react";
import { providers, type ModelProvider } from "@/lib/api";
import { ProviderHealthCard } from "@/components/system/ProviderHealthCard";
import { toast } from "sonner";

const PROVIDER_TYPES = ["openai", "anthropic", "gemini", "local"] as const;

const PROVIDER_DEFAULTS: Record<string, { base_url?: string; note?: string }> = {
  openai: { base_url: "https://api.openai.com/v1", note: "Standard OpenAI API. Supports GPT-4o, o1, o3." },
  anthropic: { base_url: "https://api.anthropic.com", note: "Anthropic API. Supports Claude Opus 4, Sonnet 4, Haiku 4." },
  gemini: { base_url: "https://generativelanguage.googleapis.com", note: "Google Gemini API. Supports Gemini 2.0 Flash and Pro." },
  local: { base_url: "http://localhost:11434", note: "OpenAI-compatible local server (Ollama, LM Studio, etc.)." },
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
  base_url: PROVIDER_DEFAULTS.openai.base_url!,
  secret_ref: "",
  retry_policy: { max_attempts: 3, initial_delay: 1 },
  circuit_breaker_policy: { failure_threshold: 5, cooldown_seconds: 60 },
};

export default function ProvidersPage() {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState<ProviderFormData>(DEFAULT_FORM);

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
      toast.success("Provider added");
    },
    onError: () => toast.error("Failed to add provider"),
  });

  const setProviderType = (type: typeof PROVIDER_TYPES[number]) => {
    setForm({
      ...form,
      provider_type: type,
      base_url: PROVIDER_DEFAULTS[type]?.base_url ?? "",
    });
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b px-8 py-4">
        <div className="flex items-center gap-3 mb-1">
          <Link href="/projects" className="text-gray-400 hover:text-gray-700 transition">
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <h1 className="text-xl font-bold">Model Providers</h1>
        </div>
        <p className="text-sm text-gray-500 ml-8">Configure AI provider connections, circuit breakers, and retry policies</p>
      </header>

      <main className="max-w-5xl mx-auto px-8 py-8">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-2">
            <Settings className="h-5 w-5 text-gray-500" />
            <h2 className="font-semibold">{allProviders?.length ?? 0} provider{allProviders?.length !== 1 ? "s" : ""}</h2>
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

      {/* Create provider modal */}
      {showCreate && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 bg-white border-b px-8 py-5 flex items-center justify-between">
              <h2 className="text-xl font-bold">Add provider</h2>
              <button onClick={() => setShowCreate(false)} className="p-2 rounded-lg hover:bg-gray-100 text-gray-400">
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="px-8 py-6 space-y-5">
              {/* Provider type selector */}
              <div>
                <label className="block text-sm font-medium mb-2">Provider type *</label>
                <div className="grid grid-cols-4 gap-2">
                  {PROVIDER_TYPES.map((type) => (
                    <button
                      key={type}
                      type="button"
                      onClick={() => setProviderType(type)}
                      className={`py-2 rounded-lg border text-sm font-medium transition capitalize ${
                        form.provider_type === type
                          ? "border-blue-500 bg-blue-50 text-blue-700"
                          : "border-gray-200 hover:border-gray-300 text-gray-600"
                      }`}
                    >
                      {type}
                    </button>
                  ))}
                </div>
                {PROVIDER_DEFAULTS[form.provider_type]?.note && (
                  <p className="text-xs text-gray-500 mt-1.5 flex items-start gap-1">
                    <Info className="h-3 w-3 mt-0.5 shrink-0" />
                    {PROVIDER_DEFAULTS[form.provider_type].note}
                  </p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium mb-1.5">Display name *</label>
                <input
                  className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder={`e.g. Production ${form.provider_type}`}
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1.5">Base URL</label>
                <input
                  className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                  value={form.base_url}
                  onChange={(e) => setForm({ ...form, base_url: e.target.value })}
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1.5">API Key / Secret reference *</label>
                <input
                  type="password"
                  className="w-full border rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                  placeholder="sk-... or env:MY_API_KEY"
                  value={form.secret_ref}
                  onChange={(e) => setForm({ ...form, secret_ref: e.target.value })}
                />
                <p className="text-xs text-gray-400 mt-1">
                  Prefix with <code className="bg-gray-100 px-1 rounded">env:</code> to read from an environment variable
                </p>
              </div>

              {/* Retry policy */}
              <div>
                <label className="block text-sm font-medium mb-2">Retry policy</label>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Max attempts</label>
                    <input
                      type="number"
                      min={1}
                      max={10}
                      className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      value={form.retry_policy.max_attempts}
                      onChange={(e) => setForm({ ...form, retry_policy: { ...form.retry_policy, max_attempts: parseInt(e.target.value) } })}
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Initial delay (s)</label>
                    <input
                      type="number"
                      min={0.1}
                      step={0.1}
                      className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      value={form.retry_policy.initial_delay}
                      onChange={(e) => setForm({ ...form, retry_policy: { ...form.retry_policy, initial_delay: parseFloat(e.target.value) } })}
                    />
                  </div>
                </div>
              </div>

              {/* Circuit breaker */}
              <div>
                <label className="block text-sm font-medium mb-2">Circuit breaker</label>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Failure threshold</label>
                    <input
                      type="number"
                      min={1}
                      className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      value={form.circuit_breaker_policy.failure_threshold}
                      onChange={(e) => setForm({ ...form, circuit_breaker_policy: { ...form.circuit_breaker_policy, failure_threshold: parseInt(e.target.value) } })}
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Cooldown (s)</label>
                    <input
                      type="number"
                      min={10}
                      className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      value={form.circuit_breaker_policy.cooldown_seconds}
                      onChange={(e) => setForm({ ...form, circuit_breaker_policy: { ...form.circuit_breaker_policy, cooldown_seconds: parseInt(e.target.value) } })}
                    />
                  </div>
                </div>
              </div>
            </div>

            <div className="sticky bottom-0 bg-white border-t px-8 py-4 flex gap-3">
              <button
                onClick={() => setShowCreate(false)}
                className="flex-1 px-4 py-2.5 border rounded-lg text-sm hover:bg-gray-50 transition"
              >
                Cancel
              </button>
              <button
                onClick={() => create.mutate()}
                disabled={!form.name || !form.secret_ref || create.isPending}
                className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 transition"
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
