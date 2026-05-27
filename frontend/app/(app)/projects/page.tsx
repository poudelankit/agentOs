"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Bot, Plus, ChevronRight, Clock, Trash2 } from "lucide-react";
import { projects, type Project } from "@/lib/api";
import { cn, statusColor, formatRelativeTime } from "@/lib/utils";
import { toast } from "sonner";

export default function ProjectsPage() {
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ name: "", goal: "", description: "" });
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const qc = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ["projects"],
    queryFn: projects.list,
  });

  const create = useMutation({
    mutationFn: (d: typeof form) => projects.create(d),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      setShowCreate(false);
      setForm({ name: "", goal: "", description: "" });
      toast.success("Project created");
    },
    onError: () => toast.error("Failed to create project"),
  });

  const deleteProject = useMutation({
    mutationFn: (id: string) => projects.delete(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      setConfirmDeleteId(null);
      toast.success("Project deleted");
    },
    onError: () => toast.error("Failed to delete project"),
  });

  const projectToDelete = data?.find((p) => p.id === confirmDeleteId);

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="max-w-5xl mx-auto px-8 py-10">
        <div className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-2xl font-bold mb-1">Projects</h1>
            <p className="text-gray-500">Your AI project teams</p>
          </div>
          <button
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
          >
            <Plus className="h-4 w-4" /> New Project
          </button>
        </div>

        {isLoading ? (
          <div className="grid gap-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-24 bg-white rounded-xl border animate-pulse" />
            ))}
          </div>
        ) : !data?.length ? (
          <div className="text-center py-24 text-gray-400">
            <Bot className="h-12 w-12 mx-auto mb-4 opacity-30" />
            <p className="text-lg font-medium">No projects yet</p>
            <p className="text-sm mt-1">Create your first AI project team</p>
            <button
              onClick={() => setShowCreate(true)}
              className="mt-6 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition"
            >
              Create project
            </button>
          </div>
        ) : (
          <div className="grid gap-3">
            {data.map((p) => (
              <div key={p.id} className="relative group">
                <Link
                  href={`/projects/${p.id}`}
                  className="flex items-center justify-between bg-white border rounded-xl px-6 py-4 hover:border-blue-200 hover:shadow-sm transition pr-14"
                >
                  <div>
                    <div className="flex items-center gap-3 mb-1">
                      <h3 className="font-semibold text-gray-900">{p.name}</h3>
                      <span className={cn("text-xs px-2 py-0.5 rounded-full font-medium", statusColor(p.status))}>
                        {p.status}
                      </span>
                    </div>
                    {p.goal && <p className="text-sm text-gray-500 line-clamp-1">{p.goal}</p>}
                    <div className="flex items-center gap-1 mt-1 text-xs text-gray-400">
                      <Clock className="h-3 w-3" />
                      {formatRelativeTime(p.created_at)}
                    </div>
                  </div>
                  <ChevronRight className="h-5 w-5 text-gray-300 group-hover:text-blue-500 transition" />
                </Link>

                {/* Delete button — sits over the card, doesn't trigger nav */}
                <button
                  onClick={(e) => { e.preventDefault(); setConfirmDeleteId(p.id); }}
                  className="absolute right-12 top-1/2 -translate-y-1/2 p-2 rounded-lg opacity-0 group-hover:opacity-100 hover:bg-red-50 text-gray-300 hover:text-red-500 transition"
                  title="Delete project"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create project modal */}
      {showCreate && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md p-8">
            <h2 className="text-xl font-bold mb-6">New project</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">Project name *</label>
                <input
                  className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="e.g. Nepal Tourist App"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  onKeyDown={(e) => e.key === "Enter" && form.name && create.mutate(form)}
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1">Goal</label>
                <textarea
                  className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  rows={3}
                  placeholder="What should this project achieve?"
                  value={form.goal}
                  onChange={(e) => setForm({ ...form, goal: e.target.value })}
                />
              </div>
            </div>
            <div className="flex gap-3 mt-6">
              <button
                onClick={() => setShowCreate(false)}
                className="flex-1 px-4 py-2 border rounded-lg text-sm hover:bg-gray-50 transition"
              >
                Cancel
              </button>
              <button
                onClick={() => create.mutate(form)}
                disabled={!form.name || create.isPending}
                className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 disabled:opacity-50 transition"
              >
                {create.isPending ? "Creating…" : "Create project"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Delete confirmation modal */}
      {confirmDeleteId && projectToDelete && (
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
              <span className="font-semibold">{projectToDelete.name}</span> and all its
              runs, agents, and data.
            </p>
            <p className="text-xs text-red-600 font-medium bg-red-50 rounded-lg px-3 py-2 mb-6">
              This action cannot be undone.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setConfirmDeleteId(null)}
                className="flex-1 px-4 py-2 border rounded-lg text-sm hover:bg-gray-50 transition"
              >
                Cancel
              </button>
              <button
                onClick={() => deleteProject.mutate(confirmDeleteId)}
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
