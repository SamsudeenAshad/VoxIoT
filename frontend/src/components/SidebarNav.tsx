"use client";

import { BookText, Cpu, Laptop, Terminal } from "lucide-react";
import type { AudioRouteMode, DeviceInfo } from "@/lib/types";

export type WorkspaceView = "console" | "hardware" | "knowledge";

interface SidebarNavProps {
  activeView: WorkspaceView;
  onSelectView: (view: WorkspaceView) => void;
  audioRouteMode: AudioRouteMode;
  onSetAudioRoute: (mode: AudioRouteMode) => Promise<void>;
  connected: boolean;
  devices: DeviceInfo[];
}

const NAV_ITEMS: {
  id: WorkspaceView;
  label: string;
  shortcut: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  { id: "console", label: "Console", shortcut: "1", icon: Terminal },
  { id: "hardware", label: "Hardware", shortcut: "2", icon: Cpu },
  { id: "knowledge", label: "Knowledge", shortcut: "3", icon: BookText },
];

function ledDot(status: string | undefined): string {
  if (status === "online") return "bg-emerald-500";
  if (status === "disabled") return "bg-amber-500";
  if (status === "error") return "bg-red-500";
  return "bg-zinc-600";
}

export function SidebarNav({
  activeView,
  onSelectView,
  audioRouteMode,
  onSetAudioRoute,
  connected,
  devices,
}: SidebarNavProps) {
  const esp32 = devices.find((d) => d.kind === "esp32");
  const bridge = devices.find((d) => d.kind === "laptop_bridge");
  const ai = devices.find((d) => d.kind === "ai_engine");

  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-chassis-700 bg-chassis-900 lg:h-screen lg:w-60 lg:border-b-0 lg:border-r">
      {/* Brand Header */}
      <div className="flex h-14 items-center justify-between border-b border-chassis-700 px-4">
        <div className="flex items-center gap-2.5">
          <span className="flex h-6 w-6 items-center justify-center rounded border border-chassis-600 bg-chassis-800 font-mono text-[11px] font-bold text-signal">
            V
          </span>
          <div className="leading-none">
            <div className="text-xs font-semibold tracking-[0.14em] text-zinc-100">
              VOXIOT
            </div>
            <div className="mt-1 font-mono text-[10px] text-zinc-500">
              EDGE VOICE RACK
            </div>
          </div>
        </div>

        <span
          className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-zinc-400"
          title={connected ? "Gateway WebSocket live" : "Gateway WebSocket disconnected"}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              connected ? "bg-emerald-500" : "bg-red-500"
            }`}
          />
          {connected ? "LIVE" : "DOWN"}
        </span>
      </div>

      {/* Navigation Links */}
      <nav className="flex gap-1 p-2 lg:flex-col lg:p-3">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectView(item.id)}
              className={`flex flex-1 items-center justify-between rounded-md px-3 py-2 text-xs font-medium transition lg:flex-none ${
                active
                  ? "bg-chassis-800 text-zinc-100 ring-1 ring-inset ring-chassis-600"
                  : "text-zinc-400 hover:bg-chassis-850 hover:text-zinc-200"
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Icon
                  className={`h-3.5 w-3.5 ${active ? "text-signal" : "text-zinc-500"}`}
                />
                {item.label}
              </span>
              <span className="hidden font-mono text-[10px] text-zinc-600 lg:inline">
                {item.shortcut}
              </span>
            </button>
          );
        })}
      </nav>

      {/* Audio Route Hardware Selector */}
      <div className="hidden border-t border-chassis-700 p-3 lg:block">
        <div className="mb-2 flex items-center justify-between">
          <span className="font-mono text-[10px] uppercase tracking-widest text-zinc-500">
            Audio Bus
          </span>
          <span className="font-mono text-[10px] text-zinc-500 tabular">16 kHz</span>
        </div>
        <div className="grid grid-cols-3 gap-1 rounded-md border border-chassis-700 bg-chassis-950 p-1">
          <button
            type="button"
            title="Laptop Mic + Laptop Speaker"
            onClick={() => void onSetAudioRoute("laptop_bridge")}
            className={`flex items-center justify-center gap-1 rounded py-1.5 font-mono text-[10px] font-medium transition ${
              audioRouteMode === "laptop_bridge"
                ? "bg-signal text-zinc-950"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <Laptop className="h-3 w-3" />
            Host
          </button>
          <button
            type="button"
            title="Laptop/Web Mic -> ESP32 MAX98357A Speaker"
            onClick={() => void onSetAudioRoute("hybrid_esp32_spk")}
            className={`flex items-center justify-center gap-1 rounded py-1.5 font-mono text-[10px] font-medium transition ${
              audioRouteMode === "hybrid_esp32_spk"
                ? "bg-signal text-zinc-950"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            Hybrid
          </button>
          <button
            type="button"
            title="ESP32 I2S Mic + ESP32 I2S Speaker"
            onClick={() => void onSetAudioRoute("esp32_i2s")}
            className={`flex items-center justify-center gap-1 rounded py-1.5 font-mono text-[10px] font-medium transition ${
              audioRouteMode === "esp32_i2s"
                ? "bg-signal text-zinc-950"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <Cpu className="h-3 w-3" />
            ESP32
          </button>
        </div>
      </div>

      {/* Bottom Live Node LED Strip */}
      <div className="mt-auto hidden border-t border-chassis-700 p-3 lg:block">
        <div className="mb-2 font-mono text-[10px] uppercase tracking-widest text-zinc-500">
          Node Telemetry
        </div>
        <div className="space-y-1.5 font-mono text-[11px]">
          <button
            type="button"
            onClick={() => onSelectView("hardware")}
            className="flex w-full items-center justify-between rounded px-2 py-1 text-left text-zinc-300 hover:bg-chassis-850"
          >
            <span className="flex items-center gap-2">
              <span className={`h-1.5 w-1.5 rounded-full ${ledDot(bridge?.status)}`} />
              laptop-bridge
            </span>
            <span className="text-[10px] uppercase text-zinc-500">
              {bridge?.status || "offline"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => onSelectView("hardware")}
            className="flex w-full items-center justify-between rounded px-2 py-1 text-left text-zinc-300 hover:bg-chassis-850"
          >
            <span className="flex items-center gap-2">
              <span className={`h-1.5 w-1.5 rounded-full ${ledDot(esp32?.status)}`} />
              esp32-main
            </span>
            <span className="text-[10px] uppercase text-zinc-500">
              {esp32?.status || "offline"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => onSelectView("hardware")}
            className="flex w-full items-center justify-between rounded px-2 py-1 text-left text-zinc-300 hover:bg-chassis-850"
          >
            <span className="flex items-center gap-2">
              <span className={`h-1.5 w-1.5 rounded-full ${ledDot(ai?.status)}`} />
              ai-engine
            </span>
            <span className="text-[10px] uppercase text-zinc-500">
              {ai?.status || "offline"}
            </span>
          </button>
        </div>
      </div>
    </aside>
  );
}
