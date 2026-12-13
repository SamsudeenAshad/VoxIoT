"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileText, RefreshCw, Save, TriangleAlert } from "lucide-react";
import type { OKFTreeSummary } from "@/lib/types";

interface KnowledgeExplorerProps {
  gatewayHttpUrl: string;
}

export function KnowledgeExplorer({ gatewayHttpUrl }: KnowledgeExplorerProps) {
  const [tree, setTree] = useState<OKFTreeSummary | null>(null);
  const [selectedPath, setSelectedPath] = useState<string>("index.md");
  const [content, setContent] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  const loadTree = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${gatewayHttpUrl}/api/knowledge/tree`);
      if (!res.ok) throw new Error(`Status ${res.status}`);
      const data: OKFTreeSummary = await res.json();
      setTree(data);
      setStatusNote(null);
    } catch {
      setStatusNote("AI Engine offline — start backend to browse & edit OKF files.");
    } finally {
      setLoading(false);
    }
  }, [gatewayHttpUrl]);

  const loadFile = useCallback(
    async (relPath: string) => {
      setSelectedPath(relPath);
      try {
        const res = await fetch(
          `${gatewayHttpUrl}/api/knowledge/file?path=${encodeURIComponent(relPath)}`
        );
        if (!res.ok) throw new Error(`Status ${res.status}`);
        const data = await res.json();
        setContent(String(data.raw || ""));
        setStatusNote(null);
      } catch (err) {
        setStatusNote(err instanceof Error ? err.message : "Failed to load file");
      }
    },
    [gatewayHttpUrl]
  );

  useEffect(() => {
    void loadTree();
    void loadFile("index.md");
  }, [loadTree, loadFile]);

  const handleSave = async () => {
    setSaving(true);
    setStatusNote(null);
    try {
      const res = await fetch(`${gatewayHttpUrl}/api/knowledge/file`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: selectedPath, content }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || `Save failed (${res.status})`);
      }
      setStatusNote(`Saved ${selectedPath} & updated OKF log.md`);
      await loadTree();
    } catch (err) {
      setStatusNote(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="rounded-2xl border border-slate-800 bg-surface-900/90 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            OKF Knowledge Base (Markdown)
          </h2>
          {tree && (
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                tree.valid
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                  : "border-amber-500/40 bg-amber-500/15 text-amber-300"
              }`}
            >
              {tree.valid ? (
                <CheckCircle2 className="h-3 w-3" />
              ) : (
                <TriangleAlert className="h-3 w-3" />
              )}
              {tree.valid ? "OKF v0.3 Valid" : `${tree.issue_count} Issues`}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => void loadTree()}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-surface-800 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-700"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-1 rounded-xl border border-slate-800 bg-surface-950/70 p-2.5 lg:col-span-4">
          {(tree?.files || []).map((f) => (
            <button
              key={f.path}
              type="button"
              onClick={() => void loadFile(f.path)}
              className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                selectedPath === f.path
                  ? "bg-cyan-500/15 text-cyan-200 ring-1 ring-cyan-500/40"
                  : "text-slate-300 hover:bg-surface-800"
              }`}
            >
              <span className="flex items-center gap-2 truncate">
                <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                <span className="truncate font-mono">{f.path}</span>
              </span>
              <span className="shrink-0 rounded bg-surface-900 px-1.5 py-0.5 text-[10px] uppercase text-slate-400">
                {f.type}
              </span>
            </button>
          ))}
          {(!tree || tree.files.length === 0) && (
            <div className="p-4 text-center text-xs text-slate-500">
              No OKF files loaded.
            </div>
          )}
        </div>

        <div className="flex flex-col gap-2.5 lg:col-span-8">
          <div className="flex items-center justify-between">
            <span className="font-mono text-xs text-cyan-300">knowledge/{selectedPath}</span>
            <button
              type="button"
              onClick={() => void handleSave()}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-40"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? "Saving..." : "Save OKF File"}
            </button>
          </div>
          <textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            rows={14}
            spellCheck={false}
            className="w-full rounded-xl border border-slate-800 bg-surface-950 p-3.5 font-mono text-xs leading-relaxed text-slate-200 focus:border-cyan-500 focus:outline-none"
          />
          {statusNote && (
            <div className="text-xs text-amber-300">{statusNote}</div>
          )}
        </div>
      </div>
    </section>
  );
}
