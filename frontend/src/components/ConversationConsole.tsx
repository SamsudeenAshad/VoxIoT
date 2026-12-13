"use client";

import { useState } from "react";
import { BookOpen, Send, Volume2, VolumeX } from "lucide-react";
import type { TurnRecord } from "@/lib/types";

interface ConversationConsoleProps {
  turns: TurnRecord[];
  streamingText: string;
  onSendPrompt: (text: string, speak: boolean) => Promise<void>;
}

export function ConversationConsole({
  turns,
  streamingText,
  onSendPrompt,
}: ConversationConsoleProps) {
  const [input, setInput] = useState("");
  const [speakReply, setSpeakReply] = useState(true);
  const [submitting, setSubmitting] = useState(false);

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
    <section className="flex flex-col rounded-2xl border border-slate-800 bg-surface-900/90 p-5 shadow-xl">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Live Transcript & Manual Override
          </h2>
          <p className="text-xs text-slate-400">
            Voice dialogue streams automatically; type here anytime for manual commands.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setSpeakReply((v) => !v)}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium ${
            speakReply
              ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
              : "border-slate-700 bg-surface-950 text-slate-400"
          }`}
        >
          {speakReply ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
          {speakReply ? "TTS On" : "Silent"}
        </button>
      </div>

      <div className="mb-4 max-h-96 min-h-[220px] flex-1 space-y-3 overflow-y-auto rounded-xl border border-slate-800/90 bg-surface-950/70 p-4">
        {turns.length === 0 && !streamingText && (
          <div className="py-12 text-center text-xs text-slate-500">
            No turns yet. Speak into your laptop microphone (or type a manual prompt below).
          </div>
        )}

        {turns.map((turn, i) => (
          <div
            key={`${turn.turn_id}-${turn.role}-${i}`}
            className={`flex flex-col ${turn.role === "user" ? "items-end" : "items-start"}`}
          >
            <div
              className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm ${
                turn.role === "user"
                  ? "bg-cyan-600/25 text-cyan-50 ring-1 ring-cyan-500/40"
                  : "bg-surface-800 text-slate-100 ring-1 ring-slate-700"
              }`}
            >
              <div className="mb-1 flex items-center gap-2 text-[10px] uppercase tracking-wider text-slate-400">
                <span>{turn.role === "user" ? "You" : "VoxIoT"}</span>
                {turn.source && <span>• {turn.source}</span>}
              </div>
              <p className="whitespace-pre-wrap leading-relaxed">{turn.text}</p>

              {turn.citations && turn.citations.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5 border-t border-slate-700/70 pt-2">
                  {turn.citations.map((c, idx) => (
                    <span
                      key={`${c.concept_id}-${idx}`}
                      className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-300"
                      title={c.snippet}
                    >
                      <BookOpen className="h-3 w-3" />
                      {c.source_type}: {c.title}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}

        {streamingText && (
          <div className="flex flex-col items-start">
            <div className="max-w-[85%] rounded-2xl bg-surface-800/90 px-3.5 py-2.5 text-sm text-cyan-100 ring-1 ring-cyan-500/40">
              <div className="mb-1 text-[10px] uppercase tracking-wider text-cyan-400">
                VoxIoT • Streaming...
              </div>
              <p className="whitespace-pre-wrap leading-relaxed">{streamingText}</p>
            </div>
          </div>
        )}
      </div>

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a manual command or 'Remind me to test ESP32 tomorrow'..."
          className="flex-1 rounded-xl border border-slate-700 bg-surface-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={submitting || !input.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Send className="h-4 w-4" />
          Send
        </button>
      </form>
    </section>
  );
}
