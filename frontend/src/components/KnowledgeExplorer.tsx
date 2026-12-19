"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, FileText, Folder, RefreshCw, Save } from "lucide-react";
import type { OKFFileNode, OKFTreeSummary } from "@/lib/types";

interface KnowledgeExplorerProps {
  gatewayHttpUrl: string;
  initialPath?: string | null;
}

export function KnowledgeExplorer({
  gatewayHttpUrl,
  initialPath,
}: KnowledgeExplorerProps) {
  const [tree, setTree] = useState<OKFTreeSummary | null>(null);
  const [selectedPath, setSelectedPath] = useState<string>(initialPath || "index.md");
  const [content, setContent] = useState<string>("");
  const [savedSnapshot, setSavedSnapshot] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  const isDirty = content !== savedSnapshot;

  const loadTree = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${gatewayHttpUrl}/api/knowledge/tree`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: OKFTreeSummary = await res.json();
      setTree(data);
      setStatusNote(null);
    } catch {
      setStatusNote("AI Engine unreachable — start backend to browse OKF files.");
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
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const raw = String(data.raw || "");
        setContent(raw);
        setSavedSnapshot(raw);
        setStatusNote(null);
      } catch (err) {
        setStatusNote(err instanceof Error ? err.message : "Failed to load file");
      }
    },
    [gatewayHttpUrl]
  );

  useEffect(() => {
    void loadTree();
  }, [loadTree]);

  useEffect(() => {
    void loadFile(initialPath || "index.md");
  }, [initialPath, loadFile]);

  const handleSave = useCallback(async () => {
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
      setSavedSnapshot(content);
      setStatusNote(`Saved ${selectedPath}`);
      await loadTree();
    } catch (err) {
      setStatusNote(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }, [gatewayHttpUrl, selectedPath, content, loadTree]);

  // Ctrl+S / Cmd+S shortcut
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (isDirty && !saving) {
          void handleSave();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleSave, isDirty, saving]);

  // Group files by parent directory for clean IDE tree view
  const groupedFiles = useMemo(() => {
    const groups: Record<string, OKFFileNode[]> = {};
    for (const f of tree?.files || []) {
      const idx = f.path.lastIndexOf("/");
      const folder = idx === -1 ? "root" : f.path.slice(0, idx);
      if (!groups[folder]) groups[folder] = [];
      groups[folder].push(f);
    }
    return Object.entries(groups).sort(([a], [b]) =>
      a === "root" ? -1 : b === "root" ? 1 : a.localeCompare(b)
    );
  }, [tree]);

  const activeNode = (tree?.files || []).find((f) => f.path === selectedPath);

  return (
    <div className="grid h-full grid-cols-1 bg-chassis-950 lg:grid-cols-12">
      {/* Left File Explorer */}
      <aside className="flex flex-col border-b border-chassis-700 bg-chassis-900 lg:col-span-3 lg:border-b-0 lg:border-r">
        <div className="flex items-center justify-between border-b border-chassis-700 px-4 py-2.5">
          <div className="flex items-center gap-2">
            <span className="font-mono text-[11px] uppercase tracking-widest text-zinc-400">
              OKF Vault
            </span>
            {tree && (
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  tree.valid ? "bg-emerald-500" : "bg-amber-500"
                }`}
                title={tree.valid ? "OKF v0.3 Valid" : `${tree.issue_count} OKF issues`}
              />
            )}
          </div>
          <button
            type="button"
            onClick={() => void loadTree()}
            className="rounded p-1 text-zinc-500 transition hover:bg-chassis-800 hover:text-zinc-200"
            title="Refresh OKF file tree"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-3">
          {groupedFiles.map(([folder, items]) => (
            <div key={folder}>
              <div className="mb-1 flex items-center gap-1.5 px-2 font-mono text-[10px] uppercase tracking-widest text-zinc-500">
                <Folder className="h-3 w-3 text-zinc-600" />
                {folder}
              </div>
              <div className="space-y-0.5">
                {items.map((f) => {
                  const shortName = f.path.includes("/")
                    ? f.path.slice(f.path.lastIndexOf("/") + 1)
                    : f.path;
                  const active = selectedPath === f.path;
                  return (
                    <button
                      key={f.path}
                      type="button"
                      onClick={() => void loadFile(f.path)}
                      className={`flex w-full items-center justify-between gap-2 rounded px-2.5 py-1.5 text-left font-mono text-xs transition ${
                        active
                          ? "bg-chassis-800 text-zinc-100 ring-1 ring-inset ring-chassis-600"
                          : "text-zinc-400 hover:bg-chassis-850 hover:text-zinc-200"
                      }`}
                    >
                      <span className="flex items-center gap-2 truncate">
                        <FileText
                          className={`h-3 w-3 shrink-0 ${
                            active ? "text-signal" : "text-zinc-600"
                          }`}
                        />
                        <span className="truncate">{shortName}</span>
                      </span>
                      <span className="shrink-0 text-[9px] uppercase text-zinc-600">
                        {f.type}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}

          {(!tree || tree.files.length === 0) && (
            <div className="px-2 py-8 font-mono text-xs text-zinc-600">
              No OKF files loaded.
            </div>
          )}
        </div>
      </aside>

      {/* Right Full-Height Markdown Editor */}
      <div className="flex flex-col lg:col-span-9">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-chassis-700 bg-chassis-900/60 px-5 py-2.5">
          <div className="flex items-center gap-2.5 font-mono text-xs">
            <span className="text-zinc-500">knowledge/</span>
            <span className="font-medium text-zinc-100">{selectedPath}</span>
            {isDirty && (
              <span
                className="inline-flex items-center gap-1 rounded bg-signal/15 px-1.5 py-0.5 text-[10px] text-signal"
                title="Unsaved edits (Ctrl+S to save)"
              >
                MODIFIED
              </span>
            )}
          </div>

          <div className="flex items-center gap-3">
            {statusNote && (
              <span className="inline-flex items-center gap-1 font-mono text-[11px] text-zinc-400">
                <Check className="h-3 w-3 text-emerald-500" />
                {statusNote}
              </span>
            )}
            <button
              type="button"
              onClick={() => void handleSave()}
              disabled={saving || !isDirty}
              className="inline-flex items-center gap-1.5 rounded bg-zinc-100 px-3 py-1 font-mono text-[11px] font-semibold text-zinc-950 transition hover:bg-signal disabled:cursor-not-allowed disabled:opacity-30"
            >
              <Save className="h-3 w-3" />
              {saving ? "SAVING..." : "SAVE"}
            </button>
          </div>
        </div>

        {/* Metadata Bar */}
        {activeNode && (activeNode.tags.length > 0 || activeNode.links.length > 0) && (
          <div className="flex flex-wrap items-center gap-2 border-b border-chassis-700/70 bg-chassis-950 px-5 py-2 font-mono text-[10px] text-zinc-500">
            <span>TYPE: {activeNode.type.toUpperCase()}</span>
            {activeNode.tags.map((tag) => (
              <span
                key={tag}
                className="rounded border border-chassis-700 bg-chassis-900 px-1.5 py-0.5 text-zinc-400"
              >
                #{tag}
              </span>
            ))}
            {activeNode.links.length > 0 && (
              <>
                <span className="text-zinc-700">|</span>
                <span>LINKS:</span>
                {activeNode.links.map((link) => (
                  <button
                    key={link}
                    type="button"
                    onClick={() => void loadFile(`${link}.md`)}
                    className="text-zinc-300 underline decoration-chassis-600 underline-offset-2 hover:text-signal"
                  >
                    {link}
                  </button>
                ))}
              </>
            )}
          </div>
        )}

        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          spellCheck={false}
          className="min-h-[460px] flex-1 resize-none bg-chassis-950 p-5 font-mono text-[13px] leading-6 text-zinc-200 focus:outline-none"
        />
      </div>
    </div>
  );
}
