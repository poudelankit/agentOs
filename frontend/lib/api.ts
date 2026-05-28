/**
 * AgentOS API client — typed wrapper around axios.
 * All API calls go through here.
 */
import axios, { type AxiosInstance } from "axios";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function createClient(): AxiosInstance {
  const client = axios.create({
    baseURL: BASE_URL,
    headers: { "Content-Type": "application/json" },
    timeout: 30_000,
  });

  // Attach auth token
  client.interceptors.request.use((config) => {
    if (typeof window !== "undefined") {
      const token = localStorage.getItem("access_token");
      if (token) config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  });

  // Auto-logout on 401
  client.interceptors.response.use(
    (res) => res,
    (err) => {
      if (err.response?.status === 401 && typeof window !== "undefined") {
        localStorage.removeItem("access_token");
        window.location.href = "/login";
      }
      return Promise.reject(err);
    }
  );

  return client;
}

export const api = createClient();

// ── Types ─────────────────────────────────────────────────────────────────────

export interface User {
  id: string;
  email: string;
  display_name: string | null;
  status: string;
  is_superuser: boolean;
  created_at: string;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  goal: string | null;
  status: string;
  final_decider_type: string;
  decision_policy: Record<string, unknown>;
  review_policy: Record<string, unknown>;
  cost_policy: Record<string, unknown>;
  owner_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface Agent {
  id: string;
  project_id: string;
  name: string;
  role: string;
  authority_level: "worker" | "reviewer" | "super";
  model_id: string;
  system_prompt: string;
  tools_allowed: string[];
  memory_access_level: string;
  can_make_final_decision: boolean;
  is_active: boolean;
  version: number;
  created_at: string;
}

export interface Upload {
  id: string;
  filename: string;
  content_type: string;
  category: "image" | "document" | "text";
  size_bytes: number;
  created_at: string;
}

export interface AttachmentRef {
  upload_id: string;
  filename: string;
  content_type: string;
  category: "image" | "document" | "text";
  storage_path: string;
}

export interface Run {
  id: string;
  project_id: string;
  user_request: string;
  attachments: AttachmentRef[];
  status: string;
  current_phase: string | null;
  error_message: string | null;
  final_output: {
    summary?: string;
    findings?: string[];
    recommendations?: string[];
    risks?: string[];
    confidence?: number;
    [key: string]: unknown;
  } | null;
  retry_count: number;
  created_at: string;
  completed_at: string | null;
}

export interface TaskOutput {
  task_id: string;
  task_title: string;
  task_objective: string;
  task_status: string;
  task_sequence_order: number;
  output_id: string | null;
  output: {
    summary?: string;
    findings?: string[];
    assumptions?: string[];
    risks?: string[];
    recommendations?: string[];
    sources?: string[];
    confidence?: number;
    needs_review?: boolean;
    needs_clarification?: boolean;
    deviation_flags?: string[];
    tasks?: unknown[];
    [key: string]: unknown;
  } | null;
  confidence: number | null;
  output_status: string | null;
  deviation_flags: string[];
  model_name_used: string | null;
  output_created_at: string | null;
}

export interface Task {
  id: string;
  title: string;
  objective: string;
  status: string;
  priority: string;
  assigned_agent_id: string | null;
  expires_at: string | null;
  created_at: string;
}

export interface RunEvent {
  id: string;
  sequence: number;
  event_type: string;
  actor_type: string;
  actor_id: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ModelProvider {
  id: string;
  name: string;
  provider_type: string;
  base_url: string | null;
  auth_type: string;
  secret_ref: string;
  is_active: boolean;
  retry_policy: Record<string, unknown>;
  rate_limit_policy: Record<string, unknown>;
  circuit_breaker_policy: Record<string, unknown>;
  created_at: string;
}

export interface ProviderModel {
  id: string;
  provider_id: string;
  model_name: string;
  display_name: string | null;
  context_window: number | null;
  capabilities: Record<string, unknown>;
  cost_profile: Record<string, unknown>;
  is_active: boolean;
  created_at: string;
}

export interface DiscoveredModel {
  model_name: string;
  display_name: string | null;
  context_window: number | null;
}

export interface ProviderHealth {
  provider_id: string;
  circuit_state: "closed" | "open" | "half_open";
  failure_count: number;
  success_count: number;
  last_success_at: string | null;
  last_failure_at: string | null;
  cooldown_until: string | null;
}

export interface Decision {
  id: string;
  project_id: string;
  task_id: string | null;
  decider_type: string;
  decider_id: string;
  decision: string;
  reason: string | null;
  status: string;
  created_at: string;
}

export interface MemoryItem {
  id: string;
  project_id: string;
  source_type: string;
  source_id: string;
  memory_status: string;
  title: string | null;
  content: string;
  created_at: string;
}

export interface RunArtifact {
  id: string;
  run_id: string;
  task_id: string | null;
  agent_id: string | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  description: string | null;
  created_at: string;
}

export interface HitlRequest {
  id: string;
  project_id: string;
  run_id: string;
  task_id: string | null;
  request_type: string;
  requested_by_type: string;
  requested_by_id: string;
  status: string;
  prompt: string;
  context_data: Record<string, unknown>;
  expires_at: string;
  timeout_action: string;
  resolved_at: string | null;
  created_at: string;
}

// ── Auth ──────────────────────────────────────────────────────────────────────

export const auth = {
  register: (data: { email: string; display_name?: string; password: string }) =>
    api.post("/api/auth/register", data).then((r) => r.data),

  login: (data: { email: string; password: string }) =>
    api.post("/api/auth/login", data).then((r) => r.data),

  me: () => api.get<User>("/api/me").then((r) => r.data),
};

// ── Projects ──────────────────────────────────────────────────────────────────

export const projects = {
  list: () => api.get<Project[]>("/api/projects").then((r) => r.data),
  get: (id: string) => api.get<Project>(`/api/projects/${id}`).then((r) => r.data),
  create: (data: Partial<Project>) => api.post<Project>("/api/projects", data).then((r) => r.data),
  update: (id: string, data: Partial<Project>) =>
    api.patch<Project>(`/api/projects/${id}`, data).then((r) => r.data),
  delete: (id: string) => api.delete(`/api/projects/${id}`),
  members: (id: string) => api.get(`/api/projects/${id}/members`).then((r) => r.data),
  inviteMember: (id: string, data: { email: string; role: string }) =>
    api.post(`/api/projects/${id}/members/invite`, data).then((r) => r.data),
};

// ── Agents ────────────────────────────────────────────────────────────────────

export const agents = {
  list: (projectId: string) =>
    api.get<Agent[]>(`/api/projects/${projectId}/agents`).then((r) => r.data),
  get: (id: string) => api.get<Agent>(`/api/agents/${id}`).then((r) => r.data),
  create: (projectId: string, data: Partial<Agent>) =>
    api.post<Agent>(`/api/projects/${projectId}/agents`, data).then((r) => r.data),
  update: (id: string, data: Partial<Agent>) =>
    api.patch<Agent>(`/api/agents/${id}`, data).then((r) => r.data),
  delete: (id: string) => api.delete(`/api/agents/${id}`),
  promptVersions: (id: string) =>
    api.get(`/api/agents/${id}/prompt-versions`).then((r) => r.data),
};

// ── Runs ─────────────────────────────────────────────────────────────────────

export const runs = {
  list: (projectId: string) =>
    api.get<Run[]>(`/api/projects/${projectId}/runs`).then((r) => r.data),
  get: (id: string) => api.get<Run>(`/api/runs/${id}`).then((r) => r.data),
  create: (
    projectId: string,
    data: { user_request: string; attachments?: AttachmentRef[] }
  ) => api.post<Run>(`/api/projects/${projectId}/runs`, data).then((r) => r.data),
  pause: (id: string) => api.post<Run>(`/api/runs/${id}/pause`).then((r) => r.data),
  resume: (id: string) => api.post<Run>(`/api/runs/${id}/resume`).then((r) => r.data),
  cancel: (id: string) => api.post<Run>(`/api/runs/${id}/cancel`).then((r) => r.data),
  retry: (id: string) => api.post<Run>(`/api/runs/${id}/retry`).then((r) => r.data),
  interrupt: (id: string, data: { message: string; interrupt_type?: string }) =>
    api.post(`/api/runs/${id}/interrupt`, data).then((r) => r.data),
  tasks: (id: string) => api.get<Task[]>(`/api/runs/${id}/tasks`).then((r) => r.data),
  outputs: (id: string) => api.get<TaskOutput[]>(`/api/runs/${id}/outputs`).then((r) => r.data),
  events: (id: string, afterSequence = 0) =>
    api.get<RunEvent[]>(`/api/runs/${id}/events?after_sequence=${afterSequence}`).then((r) => r.data),
};

// ── Uploads ──────────────────────────────────────────────────────────────────

export const uploads = {
  /** Upload one or more files to a project. Returns metadata for each. */
  upload: (projectId: string, files: File[]): Promise<Upload[]> => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return api
      .post<Upload[]>(`/api/projects/${projectId}/uploads`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data);
  },

  list: (projectId: string) =>
    api.get<Upload[]>(`/api/projects/${projectId}/uploads`).then((r) => r.data),

  contentUrl: (uploadId: string): string => {
    const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : "";
    return `${BASE_URL}/api/uploads/${uploadId}/content?token=${token ?? ""}`;
  },
};

// ── Providers ─────────────────────────────────────────────────────────────────

export const providers = {
  list: () => api.get<ModelProvider[]>("/api/model-providers").then((r) => r.data),
  get: (id: string) => api.get<ModelProvider>(`/api/model-providers/${id}`).then((r) => r.data),
  create: (data: Partial<ModelProvider>) =>
    api.post<ModelProvider>("/api/model-providers", data).then((r) => r.data),
  models: (id: string) =>
    api.get<ProviderModel[]>(`/api/model-providers/${id}/models`).then((r) => r.data),
  addModel: (id: string, data: Partial<ProviderModel>) =>
    api.post<ProviderModel>(`/api/model-providers/${id}/models`, data).then((r) => r.data),
  discover: (id: string) =>
    api.get<DiscoveredModel[]>(`/api/model-providers/${id}/discover`).then((r) => r.data),
  bulkImport: (id: string, models: DiscoveredModel[]) =>
    api.post<ProviderModel[]>(`/api/model-providers/${id}/models/bulk`, { models }).then((r) => r.data),
  health: (id: string) =>
    api.get<ProviderHealth>(`/api/model-providers/${id}/health`).then((r) => r.data),
  test: (id: string) =>
    api.post(`/api/model-providers/${id}/test`).then((r) => r.data),
  openCircuit: (id: string) =>
    api.post(`/api/model-providers/${id}/circuit/open`).then((r) => r.data),
  closeCircuit: (id: string) =>
    api.post(`/api/model-providers/${id}/circuit/close`).then((r) => r.data),
};

// ── Decisions ─────────────────────────────────────────────────────────────────

export const decisions = {
  list: (projectId: string) =>
    api.get<Decision[]>(`/api/projects/${projectId}/decisions`).then((r) => r.data),
  create: (data: Partial<Decision> & { project_id: string; decision: string }) =>
    api.post<Decision>("/api/decisions", data).then((r) => r.data),
};

// ── Memory ────────────────────────────────────────────────────────────────────

export const memory = {
  list: (projectId: string, status = "official") =>
    api.get<MemoryItem[]>(`/api/projects/${projectId}/memory?status=${status}`).then((r) => r.data),
  search: (projectId: string, query: string) =>
    api.post(`/api/projects/${projectId}/memory/search`, { query }).then((r) => r.data),
  promote: (id: string) => api.post(`/api/memory/${id}/promote`).then((r) => r.data),
  archive: (id: string) => api.post(`/api/memory/${id}/archive`).then((r) => r.data),
};

// ── Artifacts ────────────────────────────────────────────────────────────────

export const artifacts = {
  list: (runId: string) =>
    api.get<RunArtifact[]>(`/api/runs/${runId}/artifacts`).then((r) => r.data),

  /** URL to download a single artifact (token passed as query param for direct browser links) */
  contentUrl: (artifactId: string): string => {
    const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : "";
    return `${BASE_URL}/api/artifacts/${artifactId}/content?token=${token ?? ""}`;
  },

  /** URL to download all run artifacts as a ZIP */
  zipUrl: (runId: string): string => {
    const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : "";
    return `${BASE_URL}/api/runs/${runId}/artifacts/zip?token=${token ?? ""}`;
  },
};

// ── HITL ─────────────────────────────────────────────────────────────────────

export const hitl = {
  list: (projectId?: string, status = "pending") =>
    api
      .get<HitlRequest[]>(`/api/hitl-requests?${projectId ? `project_id=${projectId}&` : ""}status=${status}`)
      .then((r) => r.data),
  approve: (id: string, data?: { resolution_payload?: Record<string, unknown> }) =>
    api.post(`/api/hitl-requests/${id}/approve`, data ?? {}).then((r) => r.data),
  reject: (id: string, data?: { resolution_payload?: Record<string, unknown> }) =>
    api.post(`/api/hitl-requests/${id}/reject`, data ?? {}).then((r) => r.data),
};

// ── SSE helper ────────────────────────────────────────────────────────────────

export function createRunStream(
  runId: string,
  onEvent: (eventType: string, data: unknown) => void,
  afterSequence = 0
): () => void {
  const url = `${BASE_URL}/api/runs/${runId}/stream?after_sequence=${afterSequence}`;
  const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;

  // EventSource doesn't support custom headers — pass token as query param.
  // The backend sends all events as plain `data:` lines (no named `event:` prefix)
  // so onmessage fires for every event and we dispatch by event_type in the JSON.
  const es = new EventSource(`${url}&token=${token ?? ""}`);

  es.onmessage = (e: MessageEvent) => {
    try {
      const evt = JSON.parse(e.data) as Record<string, unknown>;
      const evtType = (evt.event_type as string) ?? "message";
      onEvent(evtType, evt);
      // Close the stream when the run reaches a terminal state
      if (
        evtType === "run.completed" ||
        evtType === "run.failed" ||
        evtType === "run.cancelled"
      ) {
        es.close();
      }
    } catch {
      // malformed SSE data — ignore
    }
  };

  es.onerror = () => {
    // Browser auto-reconnects per SSE spec
  };

  return () => es.close();
}
