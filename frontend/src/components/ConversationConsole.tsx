"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  CornerDownLeft,
  Mic,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import type { TurnRecord } from "@/lib/types";
import { useVoiceInput } from "@/lib/useVoiceInput";

interface ConversationConsoleProps {
  turns: TurnRecord[];
  streamingText: string;
  onSendPrompt: (text: string, speak: boolean) => Promise<void>;
  onOpenKnowledgeFile: (path: string) => void;
}

function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function formatElapsed(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function ConversationConsole({
  turns,
  streamingText,
  onSendPrompt,
  onOpenKnowledgeFile,
}: ConversationConsoleProps) {
  const [input, setInput] = useState("");
  const [speakReply, setSpeakReply] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const { recording, level, elapsedSec, micError, toggleRecording } = useVoiceInput();

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [turns.length, streamingText]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || submitting) return;
    setSubmitting(true);
    setInput("");
    try {
      await onSendPrompt(trimmed, speakReply);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex h-full min-h-[420px] flex-col bg-chassis-950">
      {/* Sub-header */}
      <div className="flex items-center justify-between border-b border-chassis-700 px-5 py-2.5">
        <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-widest text-zinc-400">
          <span>Session Log</span>
          <span className="text-zinc-600">/</span>
          <span className="text-zinc-500 tabular">{turns.length} entries</span>
        </div>

        <button
          type="button"
          onClick={() => setSpeakReply((v) => !v)}
          className="inline-flex items-center gap-2 font-mono text-[11px] text-zinc-400 transition hover:text-zinc-200"
        >
          {speakReply ? (
            <Volume2 className="h-3.5 w-3.5 text-signal" />
          ) : (
            <VolumeX className="h-3.5 w-3.5 text-zinc-600" />
          )}
          <span>TTS Output</span>
          <span
            className={`relative inline-flex h-4 w-7 items-center rounded-full transition ${
              speakReply ? "bg-signal" : "bg-chassis-700"
            }`}
          >
            <span
              className={`h-3 w-3 transform rounded-full bg-zinc-950 transition ${
                speakReply ? "translate-x-3.5" : "translate-x-0.5"
              }`}
            />
          </span>
        </button>
      </div>

      {/* Editorial Transcript Stream */}
      <div
        ref={scrollRef}
        className="flex-1 space-y-5 overflow-y-auto px-5 py-5"
      >
        {turns.length === 0 && !streamingText && (
          <div className="flex h-full flex-col items-start justify-center py-12 text-left">
            <p className="font-mono text-xs uppercase tracking-widest text-zinc-500">
              Standing By — Acoustic Input Open
            </p>
            <p className="mt-2 max-w-md text-sm leading-relaxed text-zinc-400">
              Speak hands-free into your laptop microphone, click the Mic key below to record a voice turn,
              or type a command directly.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              {[
                "What is my system status?",
                "Remind me to wire the INMP441 mic",
                "Summarize my profile from OKF",
              ].map((sample) => (
                <button
                  key={sample}
                  type="button"
                  onClick={() => setInput(sample)}
                  className="rounded border border-chassis-700 bg-chassis-900 px-2.5 py-1.5 font-mono text-[11px] text-zinc-400 transition hover:border-chassis-600 hover:text-zinc-100"
                >
                  {sample}
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.map((turn, idx) => {
          const isUser = turn.role === "user";
          return (
            <article
              key={`${turn.turn_id}-${turn.role}-${idx}`}
              className={`border-l-2 pl-4 ${
                isUser ? "border-signal" : "border-chassis-600"
              }`}
            >
              <div className="mb-1.5 flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-wider">
                <span className={isUser ? "font-semibold text-signal" : "font-semibold text-zinc-300"}>
                  {isUser ? "You" : "VoxIoT"}
                </span>
                {turn.source && <span className="text-zinc-600">{turn.source}</span>}
                {turn.created_at && (
                  <span className="text-zinc-600 tabular">{formatTime(turn.created_at)}</span>
                )}
                {turn.latency_ms?.total_ms !== undefined && (
                  <span className="text-zinc-500 tabular">
                    {turn.latency_ms.total_ms}ms
                  </span>
                )}
              </div>

              <p className="max-w-3xl whitespace-pre-wrap text-[14px] leading-6 text-zinc-100">
                {turn.text}
              </p>

              {turn.citations && turn.citations.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {turn.citations.map((c, cIdx) => {
                    const isOkf = c.source_type === "okf";
                    const mdPath = `${c.concept_id}.md`;
                    return isOkf ? (
                      <button
                        key={`${c.concept_id}-${cIdx}`}
                        type="button"
                        onClick={() => onOpenKnowledgeFile(mdPath)}
                        className="inline-flex items-center gap-1 rounded border border-chassis-700 bg-chassis-900 px-2 py-0.5 font-mono text-[10px] text-zinc-400 transition hover:border-signal/60 hover:text-zinc-100"
                        title={`Open knowledge/${mdPath}`}
                      >
                        <span>{mdPath}</span>
                        <ArrowUpRight className="h-2.5 w-2.5 text-zinc-500" />
                      </button>
                    ) : (
                      <span
                        key={`${c.concept_id}-${cIdx}`}
                        className="inline-flex items-center rounded border border-chassis-700 bg-chassis-900 px-2 py-0.5 font-mono text-[10px] text-zinc-500"
                      >
                        {c.source_type}:{c.title}
                      </span>
                    );
                  })}
                </div>
              )}
            </article>
          );
        })}

        {streamingText && (
          <article className="border-l-2 border-signal/70 pl-4">
            <div className="mb-1.5 flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-signal">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-signal" />
              <span>VoxIoT — Streaming</span>
            </div>
            <p className="max-w-3xl whitespace-pre-wrap text-[14px] leading-6 text-zinc-100">
              {streamingText}
            </p>
          </article>
        )}
      </div>

      {/* Anchored Command & Voice Input Dock */}
      <div className="border-t border-chassis-700 bg-chassis-900 p-3">
        {micError && (
          <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 px-3 py-1.5 font-mono text-[11px] text-red-300">
            {micError}
          </div>
        )}

        {recording ? (
          <div className="flex items-center justify-between gap-3 rounded-md border border-signal bg-chassis-950 px-3.5 py-2">
            <div className="flex items-center gap-3">
              <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-signal" />
              <span className="font-mono text-xs font-semibold uppercase tracking-wider text-signal">
                Recording Voice
              </span>
              <span className="font-mono text-xs text-zinc-400 tabular">
                {formatElapsed(elapsedSec)}
              </span>

              {/* Live VU Meter */}
              <div className="hidden items-end gap-0.5 sm:flex" aria-label="Microphone level">
                {[12, 24, 36, 48, 60, 72, 84, 96].map((thresh) => (
                  <span
                    key={thresh}
                    className={`h-3 w-1 rounded-sm transition-colors ${
                      level >= thresh ? "bg-signal" : "bg-chassis-700"
                    }`}
                  />
                ))}
              </div>
            </div>

            <button
              type="button"
              onClick={toggleRecording}
              className="inline-flex items-center gap-1.5 rounded bg-signal px-3 py-1 font-mono text-[11px] font-semibold text-zinc-950 transition hover:bg-orange-400"
            >
              <Square className="h-2.5 w-2.5 fill-current" />
              SEND VOICE
            </button>
          </div>
        ) : (
          <form
            onSubmit={handleSubmit}
            className="flex items-center gap-2 rounded-md border border-chassis-700 bg-chassis-950 px-2.5 py-1.5 focus-within:border-chassis-600"
          >
            <button
              type="button"
              onClick={toggleRecording}
              className="inline-flex items-center gap-1.5 rounded border border-chassis-600 bg-chassis-800 px-2.5 py-1.5 font-mono text-[11px] font-medium text-zinc-200 transition hover:border-signal hover:text-signal"
              title="Click to record voice input (16kHz PCM -> Deepgram STT)"
            >
              <Mic className="h-3.5 w-3.5 text-signal" />
              VOICE
            </button>

            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Click VOICE to speak, or type a manual command..."
              className="flex-1 bg-transparent px-1 text-sm text-zinc-100 placeholder-zinc-600 focus:outline-none"
            />
            <button
              type="submit"
              disabled={submitting || !input.trim()}
              className="inline-flex items-center gap-1.5 rounded bg-zinc-100 px-3 py-1.5 font-mono text-[11px] font-semibold text-zinc-950 transition hover:bg-signal hover:text-zinc-950 disabled:cursor-not-allowed disabled:opacity-30"
            >
              SEND
              <CornerDownLeft className="h-3 w-3" />
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
