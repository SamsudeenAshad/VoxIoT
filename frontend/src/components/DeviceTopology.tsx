"use client";

import { useState } from "react";
import {
  Cpu,
  Database,
  Laptop,
  Lightbulb,
  Mic,
  Power,
  Radio,
  RotateCw,
  Server,
  Speaker,
  Wifi,
} from "lucide-react";
import type { DeviceInfo, ModuleInfo } from "@/lib/types";

interface DeviceTopologyProps {
  devices: DeviceInfo[];
  audioRouteMode: string;
  onToggleModule: (deviceId: string, moduleId: string, enabled: boolean) => Promise<void>;
  onDeviceCommand: (deviceId: string, command: string, args?: Record<string, unknown>) => Promise<void>;
}

function statusPillClass(status: string): string {
  switch (status) {
    case "online":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
    case "disabled":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
    case "not_attached":
      return "border-slate-700 bg-slate-800/80 text-slate-400";
    case "error":
      return "border-rose-500/40 bg-rose-500/15 text-rose-300";
    default:
      return "border-slate-700 bg-slate-900 text-slate-400";
  }
}

function DeviceIcon({ kind }: { kind: string }) {
  if (kind === "esp32") return <Cpu className="h-5 w-5 text-cyan-400" />;
  if (kind === "laptop_bridge") return <Laptop className="h-5 w-5 text-indigo-400" />;
  return <Server className="h-5 w-5 text-emerald-400" />;
}

function ModuleIcon({ kind }: { kind: string }) {
  switch (kind) {
    case "microphone":
      return <Mic className="h-4 w-4 text-cyan-300" />;
    case "speaker":
      return <Speaker className="h-4 w-4 text-indigo-300" />;
    case "led":
      return <Lightbulb className="h-4 w-4 text-amber-300" />;
    case "database":
      return <Database className="h-4 w-4 text-emerald-300" />;
    default:
      return <Radio className="h-4 w-4 text-slate-300" />;
  }
}

export function DeviceTopology({
  devices,
  audioRouteMode,
  onToggleModule,
  onDeviceCommand,
}: DeviceTopologyProps) {
  const [selectedId, setSelectedId] = useState<string>("esp32-main");

  const activeDevice =
    devices.find((d) => d.id === selectedId) || devices[0] || null;

  return (
    <section className="rounded-2xl border border-slate-800 bg-surface-900/90 p-5 shadow-xl">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Devices & Hardware Modules
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Click any node to inspect Online/Offline status, attached peripherals, and toggles.
          </p>
        </div>
      </div>

      {/* Clickable Device Cards */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        {devices.map((dev) => {
          const isSelected = activeDevice?.id === dev.id;
          const isActiveAudio =
            (audioRouteMode === "laptop_bridge" && dev.kind === "laptop_bridge") ||
            (audioRouteMode === "esp32_i2s" && dev.kind === "esp32");
          return (
            <button
              key={dev.id}
              type="button"
              onClick={() => setSelectedId(dev.id)}
              className={`group rounded-xl border p-4 text-left transition ${
                isSelected
                  ? "border-cyan-400/70 bg-surface-800 ring-1 ring-cyan-400/40"
                  : "border-slate-800 bg-surface-950/70 hover:border-slate-700 hover:bg-surface-800/60"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="rounded-lg border border-slate-700/80 bg-surface-900 p-2">
                    <DeviceIcon kind={dev.kind} />
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-slate-100">{dev.name}</div>
                    <div className="font-mono text-[11px] text-slate-500">{dev.id}</div>
                  </div>
                </div>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase ${statusPillClass(dev.status)}`}
                >
                  {dev.status}
                </span>
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                {isActiveAudio && (
                  <span className="rounded-md border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase text-cyan-300">
                    Active Voice Route
                  </span>
                )}
                {dev.modules.map((m) => (
                  <span
                    key={m.id}
                    className={`rounded-md border px-2 py-0.5 text-[10px] ${statusPillClass(m.status)}`}
                  >
                    {m.id}: {m.status.replace("_", " ")}
                  </span>
                ))}
              </div>
            </button>
          );
        })}
      </div>

      {/* Selected Node Inspector */}
      {activeDevice && (
        <div className="mt-4 rounded-xl border border-slate-800 bg-surface-950/90 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2.5">
              <DeviceIcon kind={activeDevice.kind} />
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  {activeDevice.name} — Module Inspector
                </h3>
                <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
                  <span>Transport: {activeDevice.transport || "unknown"}</span>
                  {activeDevice.firmware_version && (
                    <span>FW: v{activeDevice.firmware_version}</span>
                  )}
                  {activeDevice.last_seen && (
                    <span>
                      Last Seen: {new Date(activeDevice.last_seen).toLocaleTimeString()}
                    </span>
                  )}
                </div>
              </div>
            </div>

            {activeDevice.kind === "esp32" && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => void onDeviceCommand(activeDevice.id, "ping")}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-surface-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                >
                  <Wifi className="h-3.5 w-3.5" /> Ping
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void onDeviceCommand(activeDevice.id, "set_led", { on: true })
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-xs text-amber-300 hover:bg-amber-500/20"
                >
                  <Lightbulb className="h-3.5 w-3.5" /> LED On
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void onDeviceCommand(activeDevice.id, "set_led", { on: false })
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-surface-800 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-700"
                >
                  LED Off
                </button>
                <button
                  type="button"
                  onClick={() => void onDeviceCommand(activeDevice.id, "reboot")}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 text-xs text-rose-300 hover:bg-rose-500/20"
                >
                  <RotateCw className="h-3.5 w-3.5" /> Reboot
                </button>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {activeDevice.modules.map((mod: ModuleInfo) => (
              <div
                key={mod.id}
                className="flex items-center justify-between gap-3 rounded-lg border border-slate-800 bg-surface-900/70 px-3.5 py-3"
              >
                <div className="flex items-center gap-3">
                  <ModuleIcon kind={mod.kind} />
                  <div>
                    <div className="text-xs font-semibold text-slate-100">{mod.name}</div>
                    <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-400">
                      <span
                        className={`rounded border px-1.5 py-0.2 text-[10px] font-medium uppercase ${statusPillClass(mod.status)}`}
                      >
                        {mod.status.replace("_", " ")}
                      </span>
                      <span>{mod.attached ? "Hardware Attached" : "Not Attached Yet"}</span>
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => void onToggleModule(activeDevice.id, mod.id, !mod.enabled)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                    mod.enabled
                      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                      : "border-slate-700 bg-slate-800 text-slate-400 hover:bg-slate-700"
                  }`}
                >
                  <Power className="h-3.5 w-3.5" />
                  {mod.enabled ? "Enabled" : "Disabled"}
                </button>
              </div>
            ))}
          </div>

          {activeDevice.metrics && Object.keys(activeDevice.metrics).length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-800/80 pt-3">
              {Object.entries(activeDevice.metrics).map(([k, v]) => (
                <span
                  key={k}
                  className="rounded-md border border-slate-800 bg-surface-900 px-2 py-0.5 font-mono text-[11px] text-slate-400"
                >
                  {k}: <strong className="text-slate-200">{String(v)}</strong>
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
