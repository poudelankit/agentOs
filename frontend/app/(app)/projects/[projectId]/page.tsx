"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  Bot, Play, Users, Database, Zap, CheckCircle, Activity, ArrowLeft, Bell, Trash2,
  Paperclip, X, FileText, Image as ImageIcon, FileType, RefreshCw,
} from "lucide-react";
import { projects, runs, agents, decisions as decisionsApi, hitl, uploads, type Upload, type AttachmentRef } from "@/lib/api";
import { cn, statusColor, formatRelativeTime } from "@/lib/utils";
import { HitlQueue } from "@/components/hitl/HitlQueue";
import { MemoryExplorer } from "@/components/memory/MemoryExplorer";
import { useState, useRef } from "react";
import { toast } from "sonner";

export default function ProjectPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const router = useRouter();
  const [activeTab, setActiveTab] = useState<"overview" | "runs" | "agents" | "decisions" | "memory" | "team" | "approvals">("overview");
  const [runRequest, setRunRequest] = useState("");
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [uploadedAttachments, setUploadedAttachments] = useState<Upload[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const qc = useQueryClient();

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projects.get(projectId),
  });

  const { data: projectRuns } = useQuery({
    queryKey: ["runs", projectId],
    queryFn: () => runs.list(projectId),
    enabled: activeTab === "runs" || activeTab === "overview",
  });

  const { data: projectAgents } = useQuery({
    queryKey: ["agents", projectId],
    queryFn: () => agents.list(projectId),
    enabled: activeTab === "agents" || activeTab === "overview",
  });

  const { data: projectDecisions } = useQuery({
    queryKey: ["decisions", projectId],
    queryFn: () => decisionsApi.list(projectId),
    enabled: activeTab === "decisions",
  });

  const { data: pendingHitl } = useQuery({
    queryKey: ["hitl", projectId],
    queryFn: () => hitl.list(projectId, "pending"),
    refetchInterval: 30_000,
  });

  const deleteProject = useMutation({
    mutationFn: () => projects.delete(projectId),
    onSuccess: () => {
      toast.success("Project deleted");
      router.push("/projects");
    },
    onError: () => toast.error("Failed to delete project"),
  });

  const createRun = useMutation({
    mutationFn: async () => {
      // Step 1: Upload any newly selected files
      let allAttachments: Upload[] = [...uploadedAttachments];
      if (pendingFiles.length > 0) {
        setIsUploading(true);
        try {
          const uploaded = await uploads.upload(projectId, pendingFiles);
          allAttachments = [...allAttachments, ...uploaded];
          setUploadedAttachments(allAttachments);
          setPendingFiles([]);
        } finally {
          setIsUploading(false);
        }
      }

      // Step 2: Create the run with attachment refs
      const attachmentRefs: AttachmentRef[] = allAttachments.map((u) => ({
        upload_id: u.id,
        filename: u.filename,
        content_type: u.content_type,
        category: u.category,
        storage_path: "",  // backend resolves this from upload_id
      }));

      return runs.create(projectId, {
        user_request: runRequest,
        attachments: attachmentRefs,
      });
    },
    onSuccess: (run) => {
      setRunRequest("");
      setPendingFiles([]);
      setUploadedAttachments([]);
      qc.invalidateQueries({ queryKey: ["runs", projectId] });
      router.push(`/projects/${projectId}/runs/${run.id}`);
    },
    onError: (err: unknown) => {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(msg ?? "Failed to start run");
    },
  });

  const retryRun = useMutation({
    mutationFn: (runId: string) => runs.retry(runId),
    onSuccess: (run) => {
      qc.invalidateQueries({ queryKey: ["runs", projectId] });
      router.push(`/projects/${projectId}/runs/${run.id}`);
    },
    onError: () => toast.error("Failed to retry run"),
  });

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    if (files.length === 0) return;
    const combined = [...pendingFiles, ...files].slice(0, 10);
    setPendingFiles(combined);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const removeFile = (idx: number) => {
    setPendingFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const removeUpload = (idx: number) => {
    setUploadedAttachments((prev) => prev.filter((_, i) => i !== idx));
  };

  const tabs = [
    { id: "overview", label: "Overview", icon: Activity },
    { id: "runs", label: "Runs", icon: Play },
    { id: "agents", label: "Agents", icon: Bot },
    { id: "approvals", label: "Approvals", icon: Bell, badge: pendingHitl?.length ?? 0 },
    { id: "decisions", label: "Decisions", icon: CheckCircle },
    { id: "memory", label: "Memory", icon: Database },
    { id: "team", label: "Team", icon: Users },
  ] as const;

  if (!project) {
    return <div className="min-h-screen bg-gray-50 flex items-center justify-center text-gray-400">Loading…</div>;
  }

  return (
    <div className="bg-gray-50">
      {/* Header */}
      <header className="bg-white border-b px-8 py-4">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-3">
            <Link href="/projects" className="text-gray-400 hover:text-gray-700 transition">
              <ArrowLeft className="h-5 w-5" />
            </Link>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold">{project.name}</h1>
                <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium", statusColor(project.status))}>
                  {project.status}
                </span>
                {(pendingHitl?.length ?? 0) > 0 && (
                  <span className="text-xs px-2 py-0.5 rounded-full font-medium bg-amber-100 text-amber-800 animate-pulse">
                    {pendingHitl?.length} approval{pendingHitl!.length > 1 ? "s" : ""} pending
                  </span>
                )}
              </div>
              {project.goal && <p className="text-sm text-gray-500">{project.goal}</p>}
            </div>
          </div>
          <button
            onClick={() => setShowDeleteConfirm(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition"
            title="Delete project"
          >
            <Trash2 className="h-4 w-4" />
            Delete
          </button>
        </div>
        {/* Tabs */}
        <div className="flex gap-1 flex-wrap">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const badge = "badge" in tab ? tab.badge : 0;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={cn(
                  "flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition",
                  activeTab === tab.id
                    ? "bg-blue-50 text-blue-700"
                    : "text-gray-500 hover:text-gray-700 hover:bg-gray-100"
                )}
              >
                <Icon className="h-3.5 w-3.5" />
                {tab.label}
                {badge > 0 && (
                  <span className="ml-0.5 px-1.5 py-0.5 bg-amber-500 text-white text-xs rounded-full leading-none">
                    {badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-8 py-8">
        {/* ── Quick run input ── */}
        <div className="bg-white border rounded-xl p-5 mb-6">
          {/* Attachment chips */}
          {(uploadedAttachments.length > 0 || pendingFiles.length > 0) && (
            <div className="flex flex-wrap gap-2 mb-3">
              {uploadedAttachments.map((u, i) => (
                <AttachmentChip
                  key={u.id}
                  name={u.filename}
                  category={u.category}
                  size={u.size_bytes}
                  onRemove={() => removeUpload(i)}
                  uploaded
                />
              ))}
              {pendingFiles.map((f, i) => (
                <AttachmentChip
                  key={`${f.name}-${i}`}
                  name={f.name}
                  category={fileCategory(f)}
                  size={f.size}
                  onRemove={() => removeFile(i)}
                  uploaded={false}
                />
              ))}
            </div>
          )}

          <div className="flex gap-2">
            {/* Hidden file input */}
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept="image/*,application/pdf,text/*,.py,.ts,.tsx,.jsx,.md,.yaml,.yml,.sh,.sql,.csv,.json,.xml"
              className="hidden"
              onChange={handleFileSelect}
            />
            {/* Attach button */}
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={pendingFiles.length + uploadedAttachments.length >= 10}
              className="flex-shrink-0 flex items-center justify-center w-10 h-10 border rounded-lg text-gray-400 hover:text-blue-600 hover:border-blue-400 hover:bg-blue-50 disabled:opacity-40 transition"
              title="Attach files (images, PDFs, code)"
            >
              <Paperclip className="h-4 w-4" />
            </button>

            <input
              className="flex-1 border rounded-lg px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="What should your agents work on? e.g. 'Design the backend architecture for the tourist app'"
              value={runRequest}
              onChange={(e) => setRunRequest(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && runRequest && createRun.mutate()}
            />
            <button
              onClick={() => createRun.mutate()}
              disabled={!runRequest || createRun.isPending || isUploading}
              className="flex-shrink-0 flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 disabled:opacity-50 transition"
            >
              <Play className="h-4 w-4" />
              {isUploading ? "Uploading…" : createRun.isPending ? "Starting…" : "Run"}
            </button>
          </div>

          {(pendingFiles.length + uploadedAttachments.length) > 0 && (
            <p className="text-xs text-gray-400 mt-2">
              {pendingFiles.length + uploadedAttachments.length} file
              {pendingFiles.length + uploadedAttachments.length !== 1 ? "s" : ""} attached
              {pendingFiles.length > 0 && " (will be uploaded when you start the run)"}
            </p>
          )}
        </div>

        {/* ── Overview ── */}
        {activeTab === "overview" && (
          <div className="grid md:grid-cols-3 gap-4">
            <StatCard icon={<Play className="h-5 w-5 text-blue-500" />} label="Total runs" value={projectRuns?.length ?? 0} />
            <StatCard icon={<Bot className="h-5 w-5 text-purple-500" />} label="Agents" value={projectAgents?.length ?? 0} />
            <StatCard icon={<Zap className="h-5 w-5 text-amber-500" />} label="Pending approvals" value={pendingHitl?.length ?? 0} />

            {/* Recent runs */}
            <div className="md:col-span-3">
              <h2 className="font-semibold mb-3">Recent runs</h2>
              {(projectRuns?.slice(0, 5) ?? []).map((run) => (
                <RunRow
                  key={run.id}
                  run={run}
                  projectId={projectId}
                  onRetry={() => retryRun.mutate(run.id)}
                  retrying={retryRun.isPending && retryRun.variables === run.id}
                  compact
                />
              ))}
            </div>
          </div>
        )}

        {/* ── Runs ── */}
        {activeTab === "runs" && (
          <div className="space-y-2">
            {(projectRuns ?? []).length === 0 ? (
              <div className="text-center py-16 bg-white rounded-2xl border">
                <Play className="h-10 w-10 mx-auto mb-3 text-gray-200" />
                <p className="font-medium text-gray-700">No runs yet</p>
                <p className="text-sm text-gray-500 mt-1">Use the input above to start your first run</p>
              </div>
            ) : (
              (projectRuns ?? []).map((run) => (
                <RunRow
                  key={run.id}
                  run={run}
                  projectId={projectId}
                  onRetry={() => retryRun.mutate(run.id)}
                  retrying={retryRun.isPending && retryRun.variables === run.id}
                />
              ))
            )}
          </div>
        )}

        {/* ── Agents ── */}
        {activeTab === "agents" && (
          <div className="space-y-3">
            <div className="flex justify-between items-center mb-4">
              <h2 className="font-semibold">Project agents</h2>
              <Link
                href={`/projects/${projectId}/agents`}
                className="text-sm text-blue-600 hover:underline"
              >
                Manage agents →
              </Link>
            </div>
            {(projectAgents ?? []).map((agent) => (
              <div key={agent.id} className="bg-white border rounded-xl px-6 py-4">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-2 mb-1">
                      <h3 className="font-medium">{agent.name}</h3>
                      <span className={cn("text-xs px-2 py-0.5 rounded-full border font-medium",
                        agent.authority_level === "super" ? "bg-purple-50 text-purple-700 border-purple-200" :
                        agent.authority_level === "reviewer" ? "bg-blue-50 text-blue-700 border-blue-200" :
                        "bg-gray-50 text-gray-700 border-gray-200"
                      )}>
                        {agent.authority_level}
                      </span>
                    </div>
                    <p className="text-sm text-gray-500 line-clamp-2">{agent.role}</p>
                  </div>
                  <span className="text-xs text-gray-400">v{agent.version}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* ── Decisions ── */}
        {activeTab === "decisions" && (
          <div className="space-y-3">
            {(projectDecisions ?? []).length === 0 ? (
              <div className="text-center py-16 bg-white rounded-2xl border">
                <CheckCircle className="h-10 w-10 mx-auto mb-3 text-gray-200" />
                <p className="font-medium text-gray-700">No decisions yet</p>
                <p className="text-sm text-gray-500 mt-1">Approved decisions will appear here</p>
              </div>
            ) : (
              (projectDecisions ?? []).map((d) => (
                <div key={d.id} className="bg-white border rounded-xl px-6 py-4">
                  <p className="font-medium mb-1">{d.decision}</p>
                  {d.reason && <p className="text-sm text-gray-500">{d.reason}</p>}
                  <div className="flex items-center gap-2 mt-2 text-xs text-gray-400">
                    <CheckCircle className="h-3 w-3 text-green-500" />
                    <span>Approved by {d.decider_type}</span>
                    <span>·</span>
                    <span>{formatRelativeTime(d.created_at)}</span>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* ── Approvals ── */}
        {activeTab === "approvals" && (
          <div>
            <div className="flex items-center gap-2 mb-4">
              <h2 className="font-semibold">Pending approvals</h2>
              {(pendingHitl?.length ?? 0) > 0 && (
                <span className="text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-medium animate-pulse">
                  {pendingHitl!.length} waiting
                </span>
              )}
            </div>
            <HitlQueue requests={pendingHitl ?? []} projectId={projectId} />
          </div>
        )}

        {/* ── Memory ── */}
        {activeTab === "memory" && (
          <MemoryExplorer projectId={projectId} />
        )}

        {/* ── Team ── */}
        {activeTab === "team" && (
          <TeamTab projectId={projectId} />
        )}
      </main>

      {/* Delete project confirmation */}
      {showDeleteConfirm && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm p-8">
            <div className="flex items-center gap-3 mb-4">
              <div className="p-2 bg-red-100 rounded-lg">
                <Trash2 className="h-5 w-5 text-red-600" />
              </div>
              <h2 className="text-lg font-bold">Delete project?</h2>
            </div>
            <p className="text-sm text-gray-600 mb-2">
              This will permanently delete{" "}
              <span className="font-semibold">{project.name}</span> and all its
              runs, agents, and data.
            </p>
            <p className="text-xs text-red-600 font-medium bg-red-50 rounded-lg px-3 py-2 mb-6">
              This action cannot be undone.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setShowDeleteConfirm(false)}
                className="flex-1 px-4 py-2 border rounded-lg text-sm hover:bg-gray-50 transition"
              >
                Cancel
              </button>
              <button
                onClick={() => deleteProject.mutate()}
                disabled={deleteProject.isPending}
                className="flex-1 px-4 py-2 bg-red-600 text-white rounded-lg text-sm hover:bg-red-700 disabled:opacity-50 transition"
              >
                {deleteProject.isPending ? "Deleting…" : "Delete project"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function TeamTab({ projectId }: { projectId: string }) {
  const { data: members, isLoading } = useQuery({
    queryKey: ["members", projectId],
    queryFn: () => projects.members(projectId),
  });

  const [showInvite, setShowInvite] = useState(false);
  const [form, setForm] = useState({ email: "", role: "viewer" });
  const qc = useQueryClient();

  const invite = useMutation({
    mutationFn: () => projects.inviteMember(projectId, form),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["members", projectId] });
      setShowInvite(false);
      setForm({ email: "", role: "viewer" });
      toast.success("Invitation sent");
    },
    onError: () => toast.error("Failed to invite member"),
  });

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h2 className="font-semibold">Team members</h2>
        <button
          onClick={() => setShowInvite(true)}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
        >
          <Users className="h-4 w-4" />
          Invite member
        </button>
      </div>

      {isLoading ? (
        <div className="space-y-2">{[1, 2].map((i) => <div key={i} className="h-14 bg-white border rounded-xl animate-pulse" />)}</div>
      ) : (
        <div className="space-y-2">
          {(members ?? []).map((m: { user_id: string; email?: string; display_name?: string; role: string }) => (
            <div key={m.user_id} className="bg-white border rounded-xl px-5 py-3 flex items-center justify-between">
              <div>
                <p className="text-sm font-medium">{m.display_name ?? m.email ?? m.user_id}</p>
                {m.email && m.display_name && <p className="text-xs text-gray-400">{m.email}</p>}
              </div>
              <span className={cn(
                "text-xs px-2 py-0.5 rounded-full font-medium",
                m.role === "owner" ? "bg-purple-100 text-purple-700" :
                m.role === "admin" ? "bg-blue-100 text-blue-700" :
                m.role === "editor" ? "bg-green-100 text-green-700" :
                m.role === "reviewer" ? "bg-amber-100 text-amber-700" :
                "bg-gray-100 text-gray-600"
              )}>
                {m.role}
              </span>
            </div>
          ))}
        </div>
      )}

      {showInvite && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm p-8">
            <h2 className="text-xl font-bold mb-6">Invite team member</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1.5">Email address</label>
                <input
                  type="email"
                  className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="colleague@example.com"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1.5">Role</label>
                <select
                  className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  value={form.role}
                  onChange={(e) => setForm({ ...form, role: e.target.value })}
                >
                  <option value="viewer">Viewer</option>
                  <option value="reviewer">Reviewer</option>
                  <option value="editor">Editor</option>
                  <option value="admin">Admin</option>
                </select>
              </div>
            </div>
            <div className="flex gap-3 mt-6">
              <button onClick={() => setShowInvite(false)} className="flex-1 px-4 py-2 border rounded-lg text-sm hover:bg-gray-50">
                Cancel
              </button>
              <button
                onClick={() => invite.mutate()}
                disabled={!form.email || invite.isPending}
                className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 disabled:opacity-50"
              >
                {invite.isPending ? "Sending…" : "Send invite"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const MAX_RETRIES = 3;

function RunRow({
  run,
  projectId,
  onRetry,
  retrying,
  compact = false,
}: {
  run: { id: string; user_request: string; status: string; current_phase: string | null; created_at: string; retry_count: number };
  projectId: string;
  onRetry: () => void;
  retrying: boolean;
  compact?: boolean;
}) {
  const isFailed = run.status === "failed";
  const canRetry = isFailed && run.retry_count < MAX_RETRIES;

  return (
    <div className={cn(
      "flex items-center justify-between bg-white border rounded-xl transition group mb-2",
      compact ? "px-5 py-3" : "px-6 py-4",
      !isFailed && "hover:border-blue-200 hover:shadow-sm",
      isFailed && "border-red-100",
    )}>
      <Link
        href={`/projects/${projectId}/runs/${run.id}`}
        className="flex-1 min-w-0"
      >
        <p className={cn("font-medium line-clamp-1", compact ? "text-sm" : "text-sm")}>{run.user_request}</p>
        <div className="flex items-center gap-3 mt-1 text-xs text-gray-400">
          <span>{formatRelativeTime(run.created_at)}</span>
          {!compact && run.current_phase && <span>Phase: {run.current_phase}</span>}
        </div>
      </Link>
      <div className="flex items-center gap-2 ml-4 flex-shrink-0">
        <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium", statusColor(run.status))}>
          {run.status}
        </span>
        {canRetry && (
          <button
            onClick={(e) => { e.preventDefault(); onRetry(); }}
            disabled={retrying}
            className="flex items-center gap-1 text-xs px-2.5 py-1 rounded-full bg-blue-600 text-white font-medium hover:bg-blue-700 disabled:opacity-50 transition"
            title={`Retry run (attempt ${run.retry_count + 1}/${MAX_RETRIES})`}
          >
            <RefreshCw className={cn("h-3 w-3", retrying && "animate-spin")} />
            Retry
          </button>
        )}
        {isFailed && !canRetry && (
          <span className="text-xs text-gray-400">Max retries</span>
        )}
      </div>
    </div>
  );
}

function StatCard({ icon, label, value }: { icon: React.ReactNode; label: string; value: number }) {
  return (
    <div className="bg-white border rounded-xl p-5">
      <div className="flex items-center gap-2 mb-2">
        {icon}
        <span className="text-sm text-gray-500">{label}</span>
      </div>
      <p className="text-3xl font-bold">{value}</p>
    </div>
  );
}

// ── Attachment helpers ────────────────────────────────────────────────────────

function fileCategory(f: File): "image" | "document" | "text" {
  if (f.type.startsWith("image/")) return "image";
  if (f.type === "application/pdf") return "document";
  return "text";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function AttachmentChip({
  name,
  category,
  size,
  onRemove,
  uploaded,
}: {
  name: string;
  category: "image" | "document" | "text";
  size: number;
  onRemove: () => void;
  uploaded: boolean;
}) {
  const Icon =
    category === "image" ? ImageIcon : category === "document" ? FileType : FileText;
  return (
    <div
      className={cn(
        "flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 rounded-lg border text-xs font-medium",
        uploaded
          ? "bg-green-50 border-green-200 text-green-800"
          : "bg-gray-50 border-gray-200 text-gray-700"
      )}
    >
      <Icon className="h-3.5 w-3.5 flex-shrink-0" />
      <span className="max-w-[120px] truncate" title={name}>
        {name}
      </span>
      <span className="text-gray-400 ml-0.5">{formatBytes(size)}</span>
      <button
        onClick={onRemove}
        className="ml-0.5 p-0.5 rounded hover:bg-black/10 transition"
        title="Remove"
      >
        <X className="h-3 w-3" />
      </button>
    </div>
  );
}
