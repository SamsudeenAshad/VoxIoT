"use client";

import { Moon, Square, Sun } from "lucide-react";
import type { PipelineStage, PipelineStatus } from "@/lib/types";

const TRACK: { id: PipelineStage; code: string }[] = [
  { id: "listening", code: "VAD" },
  { id: "transcribing", code: "STT" },
  { id: "retrieving", code: "OKF" },
  { id: "thinking", code: "LLM" },
  { id: "speaking", code: "TTS" },
];

function stageIndex(stage: PipelineStage): number {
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
  onToggleWake: (awake: boolean) => Promise<void>;
}

export function PipelineBar({ pipeline, onInterrupt, onToggleWake }: PipelineBarProps) {
  const activeIdx = stageIndex(pipeline.stage);
  const isError = pipeline.stage === "error";
  const isSleeping = pipeline.stage === "sleeping";
  const isBusy = activeIdx >= 0;

  return (
    <header className="flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-chassis-700 bg-chassis-900/95 px-4 py-2 lg:px-6">
      {/* Segmented Hardware Signal Track */}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void onToggleWake(isSleeping)}
          className={`inline-flex items-center gap-2 rounded border px-2.5 py-1.5 font-mono text-[11px] font-medium tracking-wider transition ${
            isSleeping
              ? "border-chassis-600 bg-chassis-950 text-zinc-400 hover:border-signal/60 hover:text-zinc-100"
              : "border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/15"
          }`}
          title={
            isSleeping
              ? 'Udo is sleeping. Say "Hi Udo" or click to wake.'
              : 'Udo is awake. Say "Bye Udo" or click to sleep.'
          }
        >
          {isSleeping ? (
            <Moon className="h-3 w-3 text-amber-400" />
          ) : (
            <Sun className="h-3 w-3 text-emerald-400" />
          )}
          <span>{isSleeping ? "UDO · SLEEP" : "UDO · AWAKE"}</span>
        </button>

        <div className="flex items-center gap-1 rounded border border-chassis-700 bg-chassis-950 p-1">
          {TRACK.map((step, idx) => {
            const active = activeIdx === idx;
            const passed = activeIdx > idx;
            return (
              <div
                key={step.id}
                className={`flex items-center gap-1.5 rounded-sm px-2.5 py-1 font-mono text-[11px] font-medium tracking-wider transition ${
                  active
                    ? "bg-signal text-zinc-950"
                    : passed
                      ? "bg-chassis-800 text-zinc-200"
                      : "text-zinc-500"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    active
                      ? "bg-zinc-950"
                      : passed
                        ? "bg-emerald-500"
                        : "bg-zinc-700"
                  }`}
                />
                {step.code}
              </div>
            );
          })}
        </div>

        {/* Status Readout */}
        <div className="hidden items-center gap-2 text-xs xl:flex">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              isError
                ? "bg-red-500"
                : isBusy
                  ? "animate-pulse bg-signal"
                  : "bg-zinc-600"
            }`}
          />
          <span
            className={`max-w-sm truncate font-mono text-[11px] ${
              isError ? "text-red-400" : "text-zinc-400"
            }`}
            title={pipeline.detail || pipeline.stage}
          >
            {pipeline.detail || pipeline.stage.toUpperCase()}
          </span>
        </div>
      </div>

      {/* Latency Numbers & Tactile Stop Key */}
      <div className="flex items-center gap-3">
        {pipeline.latency_ms && Object.keys(pipeline.latency_ms).length > 0 && (
          <div className="hidden items-center gap-3 font-mono text-[11px] text-zinc-500 tabular md:flex">
            {Object.entries(pipeline.latency_ms).map(([k, v]) => (
              <span key={k}>
                {k.replace("_ms", "").toUpperCase()}{" "}
                <span className="text-zinc-200">{v}ms</span>
              </span>
            ))}
          </div>
        )}

        <button
          type="button"
          onClick={() => void onInterrupt()}
          className="inline-flex items-center gap-2 rounded border border-chassis-600 bg-chassis-800 px-2.5 py-1.5 font-mono text-[11px] font-medium text-zinc-200 transition hover:border-red-500/60 hover:bg-red-500/15 hover:text-red-300"
          title="Stop active speech and flush output buffer (Esc)"
        >
          <Square className="h-2.5 w-2.5 fill-current text-red-400" />
          STOP
          <kbd className="rounded bg-chassis-950 px-1 py-0.5 text-[9px] text-zinc-500">
            ESC
          </kbd>
        </button>
      </div>
    </header>
  );
}
