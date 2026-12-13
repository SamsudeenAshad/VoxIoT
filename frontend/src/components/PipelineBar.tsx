"use client";

import {
  Activity,
  Brain,
  Database,
  Ear,
  FileAudio,
  OctagonX,
  Volume2,
} from "lucide-react";
import type { PipelineStage, PipelineStatus } from "@/lib/types";

const STAGES: { id: PipelineStage; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: "listening", label: "Listening (VAD)", icon: Ear },
  { id: "transcribing", label: "STT", icon: FileAudio },
  { id: "retrieving", label: "OKF / RAG", icon: Database },
  { id: "thinking", label: "LLM", icon: Brain },
  { id: "speaking", label: "Speaking (TTS)", icon: Volume2 },
];

function stageRank(stage: PipelineStage): number {
  switch (stage) {
    case "listening":
      return 0;
    case "transcribing":
      return 1;
    case "retrieving":
      return 2;
    case "thinking":
    case "synthesizing":
      return 3;
    case "speaking":
      return 4;
    default:
      return -1;
  }
}

interface PipelineBarProps {
  pipeline: PipelineStatus;
  onInterrupt: () => Promise<void>;
}

export function PipelineBar({ pipeline, onInterrupt }: PipelineBarProps) {
  const activeRank = stageRank(pipeline.stage);
  const isBusy = pipeline.stage !== "idle" && pipeline.stage !== "error";

  return (
    <section className="rounded-2xl border border-slate-800 bg-surface-900/90 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span
            className={`inline-flex h-2.5 w-2.5 rounded-full ${
              pipeline.stage === "error"
                ? "bg-rose-500"
                : isBusy
                  ? "animate-pulse bg-emerald-400"
                  : "bg-slate-500"
            }`}
          />
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Voice Pipeline Progress
          </h2>
          <span className="rounded-full border border-slate-700 bg-surface-800 px-2.5 py-0.5 text-xs font-medium text-cyan-300">
            {pipeline.stage.toUpperCase()}
          </span>
        </div>

        <div className="flex items-center gap-3">
          {pipeline.latency_ms && Object.keys(pipeline.latency_ms).length > 0 && (
            <div className="hidden items-center gap-2 text-xs text-slate-400 sm:flex">
              {Object.entries(pipeline.latency_ms).map(([k, v]) => (
                <span
                  key={k}
                  className="rounded-md border border-slate-800 bg-surface-950 px-2 py-0.5 font-mono text-[11px]"
                >
                  {k.replace("_ms", "")}: <strong className="text-slate-200">{v}ms</strong>
                </span>
              ))}
            </div>
          )}

          <button
            type="button"
            onClick={() => void onInterrupt()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20"
            title="Immediately interrupt assistant speech and flush audio buffer"
          >
            <OctagonX className="h-3.5 w-3.5" />
            Interrupt
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
        {STAGES.map((step, idx) => {
          const Icon = step.icon;
          const isActive = activeRank === idx;
          const isCompleted = activeRank > idx;
          return (
            <div
              key={step.id}
              className={`flex items-center gap-2.5 rounded-xl border px-3 py-2.5 transition ${
                isActive
                  ? "border-cyan-400/70 bg-cyan-500/15 text-cyan-200 shadow-lg shadow-cyan-500/10"
                  : isCompleted
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                    : "border-slate-800 bg-surface-950/60 text-slate-500"
              }`}
            >
              <Icon className={`h-4 w-4 shrink-0 ${isActive ? "animate-pulse" : ""}`} />
              <span className="truncate text-xs font-medium">{step.label}</span>
            </div>
          );
        })}
      </div>

      {pipeline.detail && (
        <div className="mt-3 flex items-center gap-2 text-xs text-slate-400">
          <Activity className="h-3.5 w-3.5 text-slate-500" />
          <span>{pipeline.detail}</span>
        </div>
      )}
    </section>
  );
}
