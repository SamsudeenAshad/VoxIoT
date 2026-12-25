"use client";

import { useState } from "react";
import {
  ChevronRight,
  Cpu,
  Database,
  Laptop,
  Lightbulb,
  Mic,
  Radio,
  RotateCw,
  Server,
  Speaker,
  Wifi,
} from "lucide-react";
import type { AudioRouteMode, DeviceInfo, ModuleInfo } from "@/lib/types";

interface DeviceTopologyProps {
  devices: DeviceInfo[];
  audioRouteMode: AudioRouteMode;
  compact?: boolean;
  onToggleModule: (deviceId: string, moduleId: string, enabled: boolean) => Promise<void>;
  onDeviceCommand: (deviceId: string, command: string, args?: Record<string, unknown>) => Promise<void>;
  onSetAudioRoute?: (mode: AudioRouteMode) => Promise<void>;
}

function ledClass(status: string): string {
  switch (status) {
    case "online":
      return "bg-emerald-500";
    case "disabled":
      return "bg-amber-500";
    case "error":
      return "bg-red-500";
    default:
      return "bg-zinc-600";
  }
}

function statusLabel(status: string): string {
  switch (status) {
    case "not_attached":
      return "UNPLUGGED";
    default:
      return status.toUpperCase();
  }
}

function DeviceGlyph({ kind }: { kind: string }) {
  if (kind === "esp32") return <Cpu className="h-4 w-4 text-zinc-300" />;
  if (kind === "laptop_bridge") return <Laptop className="h-4 w-4 text-zinc-300" />;
  return <Server className="h-4 w-4 text-zinc-300" />;
}

function ModuleGlyph({ kind }: { kind: string }) {
  switch (kind) {
    case "microphone":
      return <Mic className="h-3.5 w-3.5 text-zinc-400" />;
    case "speaker":
      return <Speaker className="h-3.5 w-3.5 text-zinc-400" />;
    case "led":
      return <Lightbulb className="h-3.5 w-3.5 text-zinc-400" />;
    case "database":
      return <Database className="h-3.5 w-3.5 text-zinc-400" />;
    default:
      return <Radio className="h-3.5 w-3.5 text-zinc-400" />;
  }
}

function SwitchControl({
  checked,
  onClick,
}: {
  checked: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={onClick}
      className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition ${
        checked
          ? "border-signal bg-signal"
          : "border-chassis-600 bg-chassis-950"
      }`}
    >
      <span
        className={`h-3.5 w-3.5 transform rounded-full transition ${
          checked
            ? "translate-x-4 bg-zinc-950"
            : "translate-x-0.5 bg-zinc-500"
        }`}
      />
    </button>
  );
}

const ESP32_PINS = [
  { group: "INMP441 I2S Mic", pin: "SCK", gpio: "GPIO 14" },
  { group: "INMP441 I2S Mic", pin: "WS", gpio: "GPIO 15" },
  { group: "INMP441 I2S Mic", pin: "SD", gpio: "GPIO 32" },
  { group: "MAX98357A Amp", pin: "BCLK", gpio: "GPIO 27" },
  { group: "MAX98357A Amp", pin: "LRC", gpio: "GPIO 26" },
  { group: "MAX98357A Amp", pin: "DOUT", gpio: "GPIO 25" },
  { group: "Status Indicator", pin: "LED", gpio: "GPIO 2" },
];

export function DeviceTopology({
  devices,
  audioRouteMode,
  compact = false,
  onToggleModule,
  onDeviceCommand,
  onSetAudioRoute,
}: DeviceTopologyProps) {
  const [selectedId, setSelectedId] = useState<string>("esp32-main");
  const activeDevice =
    devices.find((d) => d.id === selectedId) || devices[0] || null;

  if (compact) {
    return (
      <div className="flex h-full flex-col border-t border-chassis-700 bg-chassis-900 lg:border-l lg:border-t-0">
        <div className="flex items-center justify-between border-b border-chassis-700 px-4 py-2.5">
          <span className="font-mono text-[11px] uppercase tracking-widest text-zinc-400">
            Hardware Patchbay
          </span>
          <span className="font-mono text-[10px] text-zinc-500">
            {devices.filter((d) => d.status === "online").length}/{devices.length} ONLINE
          </span>
        </div>

        {/* Compact Node List */}
        <div className="divide-y divide-chassis-700 border-b border-chassis-700">
          {devices.map((dev) => {
            const selected = activeDevice?.id === dev.id;
            const busTag =
              audioRouteMode === "laptop_bridge" && dev.kind === "laptop_bridge"
                ? "BUS"
                : audioRouteMode === "esp32_i2s" && dev.kind === "esp32"
                  ? "BUS"
                  : audioRouteMode === "hybrid_esp32_spk" && dev.kind === "laptop_bridge"
                    ? "MIC IN"
                    : audioRouteMode === "hybrid_esp32_spk" && dev.kind === "esp32"
                      ? "SPK OUT"
                      : null;
            return (
              <button
                key={dev.id}
                type="button"
                onClick={() => setSelectedId(dev.id)}
                className={`flex w-full items-center justify-between px-4 py-3 text-left transition ${
                  selected ? "bg-chassis-800" : "hover:bg-chassis-850"
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <span className={`h-2 w-2 rounded-full ${ledClass(dev.status)}`} />
                  <div>
                    <div className="flex items-center gap-2 text-xs font-medium text-zinc-100">
                      <span>{dev.name}</span>
                      {busTag && (
                        <span className="rounded bg-signal/15 px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase text-signal">
                          {busTag}
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 font-mono text-[10px] text-zinc-500">
                      {dev.id} · {dev.modules.length} modules
                    </div>
                  </div>
                </div>
                <ChevronRight
                  className={`h-3.5 w-3.5 transition ${
                    selected ? "text-signal" : "text-zinc-600"
                  }`}
                />
              </button>
            );
          })}
        </div>

        {/* Selected Node Inline Inspector */}
        {activeDevice && (
          <div className="flex-1 overflow-y-auto p-4">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-zinc-500">
                  Selected Node
                </div>
                <div className="mt-0.5 text-xs font-semibold text-zinc-100">
                  {activeDevice.name}
                </div>
              </div>
              <span className="font-mono text-[10px] uppercase text-zinc-400">
                {activeDevice.transport || "internal"}
              </span>
            </div>

            {activeDevice.kind === "esp32" && (
              <div className="mb-3 space-y-1.5">
                <div className="grid grid-cols-4 gap-1.5">
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "ping")}
                    className="rounded border border-chassis-700 bg-chassis-950 py-1.5 font-mono text-[10px] text-zinc-300 hover:border-chassis-600 hover:text-zinc-100"
                  >
                    PING
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "set_led", { on: true })}
                    className="rounded border border-chassis-700 bg-chassis-950 py-1.5 font-mono text-[10px] text-signal hover:border-signal/60"
                  >
                    LED ON
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "set_led", { on: false })}
                    className="rounded border border-chassis-700 bg-chassis-950 py-1.5 font-mono text-[10px] text-zinc-400 hover:text-zinc-200"
                  >
                    LED OFF
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "reboot")}
                    className="rounded border border-chassis-700 bg-chassis-950 py-1.5 font-mono text-[10px] text-red-400 hover:border-red-500/60"
                  >
                    REBOOT
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => void onDeviceCommand(activeDevice.id, "test_speaker")}
                  className="flex w-full items-center justify-center gap-1.5 rounded border border-emerald-500/40 bg-emerald-500/10 py-1.5 font-mono text-[10px] text-emerald-300 hover:bg-emerald-500/20"
                >
                  <Speaker className="h-3 w-3" /> TEST SPEAKER CHIME
                </button>
              </div>
            )}

            <div className="space-y-2">
              {activeDevice.modules.map((mod: ModuleInfo) => (
                <div
                  key={mod.id}
                  className="flex items-center justify-between gap-3 rounded-md border border-chassis-700 bg-chassis-950 px-3 py-2.5"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${ledClass(mod.status)}`} />
                      <span className="truncate text-xs font-medium text-zinc-200">
                        {mod.name}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-2 font-mono text-[10px] text-zinc-500">
                      <span>{statusLabel(mod.status)}</span>
                      <span>·</span>
                      <span>{mod.attached ? "attached" : "not attached"}</span>
                    </div>
                  </div>
                  <SwitchControl
                    checked={mod.enabled}
                    onClick={() => void onToggleModule(activeDevice.id, mod.id, !mod.enabled)}
                  />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  // Full Hardware Bench View
  return (
    <div className="flex h-full flex-col overflow-y-auto bg-chassis-950 p-5 lg:p-6">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-4 border-b border-chassis-700 pb-4">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-zinc-500">
            Hardware Bench
          </div>
          <h1 className="mt-1 text-lg font-semibold tracking-tight text-zinc-100">
            Nodes, Peripherals & Audio Routing
          </h1>
        </div>

        {onSetAudioRoute && (
          <div className="flex items-center gap-2">
            <span className="font-mono text-[11px] uppercase text-zinc-500">Active Audio Bus</span>
            <div className="inline-flex rounded border border-chassis-700 bg-chassis-900 p-0.5">
              <button
                type="button"
                onClick={() => void onSetAudioRoute("laptop_bridge")}
                className={`rounded-sm px-3 py-1 font-mono text-[11px] font-medium ${
                  audioRouteMode === "laptop_bridge"
                    ? "bg-signal text-zinc-950"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                Host Mic / Speaker
              </button>
              <button
                type="button"
                onClick={() => void onSetAudioRoute("hybrid_esp32_spk")}
                className={`rounded-sm px-3 py-1 font-mono text-[11px] font-medium ${
                  audioRouteMode === "hybrid_esp32_spk"
                    ? "bg-signal text-zinc-950"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                Hybrid (ESP32 Spk)
              </button>
              <button
                type="button"
                onClick={() => void onSetAudioRoute("esp32_i2s")}
                className={`rounded-sm px-3 py-1 font-mono text-[11px] font-medium ${
                  audioRouteMode === "esp32_i2s"
                    ? "bg-signal text-zinc-950"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                ESP32 I2S
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Node Selector Strip */}
      <div className="mb-6 grid grid-cols-1 gap-3 md:grid-cols-3">
        {devices.map((dev) => {
          const selected = activeDevice?.id === dev.id;
          return (
            <button
              key={dev.id}
              type="button"
              onClick={() => setSelectedId(dev.id)}
              className={`rounded-lg border p-4 text-left transition ${
                selected
                  ? "border-signal/70 bg-chassis-900"
                  : "border-chassis-700 bg-chassis-900/50 hover:border-chassis-600"
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <DeviceGlyph kind={dev.kind} />
                  <span className="text-sm font-medium text-zinc-100">{dev.name}</span>
                </div>
                <span className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase text-zinc-400">
                  <span className={`h-2 w-2 rounded-full ${ledClass(dev.status)}`} />
                  {dev.status}
                </span>
              </div>
              <div className="mt-3 flex items-center justify-between font-mono text-[11px] text-zinc-500">
                <span>{dev.id}</span>
                <span>{dev.transport || "internal"}</span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Two-Column Inspector + ESP32 Schematic Pinout */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {activeDevice && (
          <div className="rounded-lg border border-chassis-700 bg-chassis-900 p-5 xl:col-span-8">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-chassis-700 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${ledClass(activeDevice.status)}`} />
                  <h2 className="text-sm font-semibold text-zinc-100">{activeDevice.name}</h2>
                  {activeDevice.firmware_version && (
                    <span className="rounded bg-chassis-800 px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
                      v{activeDevice.firmware_version}
                    </span>
                  )}
                </div>
                <div className="mt-1 font-mono text-[11px] text-zinc-500">
                  ID: {activeDevice.id}
                  {activeDevice.last_seen &&
                    ` · Last heartbeat: ${new Date(activeDevice.last_seen).toLocaleTimeString()}`}
                </div>
              </div>

              {activeDevice.kind === "esp32" && (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "ping")}
                    className="inline-flex items-center gap-1.5 rounded border border-chassis-600 bg-chassis-800 px-2.5 py-1 font-mono text-[11px] text-zinc-200 hover:bg-chassis-700"
                  >
                    <Wifi className="h-3 w-3" /> PING
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "set_led", { on: true })}
                    className="inline-flex items-center gap-1.5 rounded border border-signal/50 bg-signal/10 px-2.5 py-1 font-mono text-[11px] text-signal hover:bg-signal/20"
                  >
                    <Lightbulb className="h-3 w-3" /> LED ON
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "set_led", { on: false })}
                    className="rounded border border-chassis-600 bg-chassis-800 px-2.5 py-1 font-mono text-[11px] text-zinc-400 hover:text-zinc-200"
                  >
                    LED OFF
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "test_speaker")}
                    className="inline-flex items-center gap-1.5 rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 font-mono text-[11px] text-emerald-300 hover:bg-emerald-500/20"
                  >
                    <Speaker className="h-3 w-3" /> TEST SPK
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeviceCommand(activeDevice.id, "reboot")}
                    className="inline-flex items-center gap-1.5 rounded border border-red-500/40 bg-red-500/10 px-2.5 py-1 font-mono text-[11px] text-red-300 hover:bg-red-500/20"
                  >
                    <RotateCw className="h-3 w-3" /> REBOOT
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {activeDevice.modules.map((mod) => (
                <div
                  key={mod.id}
                  className="flex items-center justify-between gap-3 rounded-md border border-chassis-700 bg-chassis-950 p-3.5"
                >
                  <div className="flex items-start gap-2.5">
                    <div className="mt-0.5 rounded bg-chassis-900 p-1.5">
                      <ModuleGlyph kind={mod.kind} />
                    </div>
                    <div>
                      <div className="text-xs font-medium text-zinc-100">{mod.name}</div>
                      <div className="mt-1 flex items-center gap-2 font-mono text-[10px]">
                        <span className={`h-1.5 w-1.5 rounded-full ${ledClass(mod.status)}`} />
                        <span className="text-zinc-400">{statusLabel(mod.status)}</span>
                        <span className="text-zinc-600">·</span>
                        <span className="text-zinc-500">
                          {mod.attached ? "Hardware detected" : "Not wired yet"}
                        </span>
                      </div>
                    </div>
                  </div>
                  <SwitchControl
                    checked={mod.enabled}
                    onClick={() => void onToggleModule(activeDevice.id, mod.id, !mod.enabled)}
                  />
                </div>
              ))}
            </div>

            {activeDevice.metrics && Object.keys(activeDevice.metrics).length > 0 && (
              <div className="mt-4 border-t border-chassis-700 pt-4">
                <div className="mb-2 font-mono text-[10px] uppercase tracking-widest text-zinc-500">
                  Live Telemetry
                </div>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {Object.entries(activeDevice.metrics).map(([k, v]) => (
                    <div
                      key={k}
                      className="rounded border border-chassis-700 bg-chassis-950 px-3 py-2 font-mono"
                    >
                      <div className="text-[10px] text-zinc-500">{k}</div>
                      <div className="mt-0.5 truncate text-xs font-medium text-zinc-200 tabular">
                        {String(v)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* ESP32 Wiring & Pinout Quick Reference */}
        <div className="bench-grid rounded-lg border border-chassis-700 bg-chassis-900 p-5 xl:col-span-4">
          <div className="mb-3 flex items-center justify-between border-b border-chassis-700 pb-3">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-widest text-signal">
                Pinout Spec
              </div>
              <h3 className="mt-0.5 text-sm font-semibold text-zinc-100">
                ESP32 DevKit (CP2102)
              </h3>
            </div>
            <span className="font-mono text-[10px] text-zinc-500">I2S 16-BIT</span>
          </div>

          <div className="divide-y divide-chassis-700/80 font-mono text-xs">
            {ESP32_PINS.map((row) => (
              <div
                key={`${row.group}-${row.pin}`}
                className="flex items-center justify-between py-2"
              >
                <div>
                  <div className="text-zinc-200">{row.pin}</div>
                  <div className="text-[10px] text-zinc-500">{row.group}</div>
                </div>
                <span className="rounded border border-chassis-600 bg-chassis-950 px-2 py-0.5 text-[11px] text-zinc-300">
                  {row.gpio}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
