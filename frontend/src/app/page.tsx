"use client";

import { Cpu, Laptop, Radio, Wifi, WifiOff } from "lucide-react";
import { ConversationConsole } from "@/components/ConversationConsole";
import { DeviceTopology } from "@/components/DeviceTopology";
import { KnowledgeExplorer } from "@/components/KnowledgeExplorer";
import { PipelineBar } from "@/components/PipelineBar";
import { useVoxIoT } from "@/lib/useVoxIoT";

export default function MissionControlPage() {
  const {
    gatewayHttpUrl,
    snapshot,
    connected,
    streamingText,
    errorMsg,
    toggleModule,
    setAudioRoute,
    sendManualPrompt,
    triggerInterrupt,
    sendDeviceCommand,
  } = useVoxIoT();

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
      {/* Top Bar */}
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-surface-900/90 px-5 py-4 shadow-xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/15 ring-1 ring-cyan-500/40">
            <Radio className="h-5 w-5 text-cyan-400" />
          </div>
          <div>
            <h1 className="text-lg font-bold tracking-tight text-slate-50">
              VoxIoT Mission Control
            </h1>
            <p className="text-xs text-slate-400">
              Personal Full-Duplex Voice Assistant • Go Gateway + LlamaIndex + OKF + ESP32
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {/* Audio Route Selector */}
          <div className="flex items-center rounded-xl border border-slate-800 bg-surface-950 p-1">
            <button
              type="button"
              onClick={() => void setAudioRoute("laptop_bridge")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                snapshot.audio_route_mode === "laptop_bridge"
                  ? "bg-cyan-500 text-slate-950"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Laptop className="h-3.5 w-3.5" />
              Laptop Audio
            </button>
            <button
              type="button"
              onClick={() => void setAudioRoute("esp32_i2s")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                snapshot.audio_route_mode === "esp32_i2s"
                  ? "bg-cyan-500 text-slate-950"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              ESP32 I2S
            </button>
          </div>

          {/* Gateway Link Status */}
          <div
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
              connected
                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                : "border-rose-500/40 bg-rose-500/15 text-rose-300"
            }`}
          >
            {connected ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
            {connected ? `Gateway Live (${snapshot.pipeline.active_clients})` : "Gateway Offline"}
          </div>
        </div>
      </header>

      {errorMsg && (
        <div className="mb-4 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
          {errorMsg}
        </div>
      )}

      <main className="space-y-6">
        <PipelineBar pipeline={snapshot.pipeline} onInterrupt={triggerInterrupt} />

        <DeviceTopology
          devices={snapshot.devices}
          audioRouteMode={snapshot.audio_route_mode}
          onToggleModule={toggleModule}
          onDeviceCommand={sendDeviceCommand}
        />

        <ConversationConsole
          turns={snapshot.recent_turns}
          streamingText={streamingText}
          onSendPrompt={sendManualPrompt}
        />

        <KnowledgeExplorer gatewayHttpUrl={gatewayHttpUrl} />
      </main>
    </div>
  );
}
