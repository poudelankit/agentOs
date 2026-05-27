"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Activity, Zap, AlertCircle, CheckCircle2, RefreshCw, Loader2 } from "lucide-react";
import { providers, type ModelProvider, type ProviderHealth } from "@/lib/api";
import { cn, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

interface ProviderHealthCardProps {
  provider: ModelProvider;
}

export function ProviderHealthCard({ provider }: ProviderHealthCardProps) {
  const qc = useQueryClient();

  const { data: health, isLoading } = useQuery({
    queryKey: ["provider-health", provider.id],
    queryFn: () => providers.health(provider.id),
    refetchInterval: 60_000,
  });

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

  const circuitInfo = health ? getCircuitInfo(health.circuit_state) : null;

  return (
    <div className={cn(
      "bg-white border rounded-2xl p-6 transition",
      !provider.is_active && "opacity-60"
    )}>
      <div className="flex items-start justify-between mb-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <h3 className="font-semibold">{provider.name}</h3>
            <span className="text-xs px-2 py-0.5 bg-gray-100 text-gray-600 rounded-full font-mono">
              {provider.provider_type}
            </span>
          </div>
          {provider.base_url && (
            <p className="text-xs text-gray-400 font-mono">{provider.base_url}</p>
          )}
        </div>

        {isLoading ? (
          <Loader2 className="h-5 w-5 text-gray-400 animate-spin" />
        ) : circuitInfo ? (
          <div className={cn("flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold", circuitInfo.className)}>
            {circuitInfo.icon}
            {circuitInfo.label}
          </div>
        ) : null}
      </div>

      {health && (
        <div className="grid grid-cols-3 gap-3 mb-4 text-center">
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
        <div className="bg-red-50 border border-red-100 rounded-lg px-3 py-2 text-xs text-red-700 mb-4 flex items-center gap-2">
          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
          Cooldown until {formatRelativeTime(health.cooldown_until)}
        </div>
      )}

      <div className="flex gap-2">
        <button
          onClick={() => testProvider.mutate()}
          disabled={testProvider.isPending}
          className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 border rounded-lg text-xs font-medium hover:bg-gray-50 transition"
        >
          {testProvider.isPending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Zap className="h-3.5 w-3.5" />
          )}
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
  );
}

function Stat({ label, value, color, small }: { label: string; value: string | number; color: string; small?: boolean }) {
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
      return {
        label: "Healthy",
        className: "bg-green-100 text-green-700",
        icon: <CheckCircle2 className="h-3.5 w-3.5" />,
      };
    case "half_open":
      return {
        label: "Testing",
        className: "bg-amber-100 text-amber-700",
        icon: <Activity className="h-3.5 w-3.5 animate-pulse" />,
      };
    case "open":
      return {
        label: "Circuit open",
        className: "bg-red-100 text-red-700",
        icon: <AlertCircle className="h-3.5 w-3.5" />,
      };
  }
}
