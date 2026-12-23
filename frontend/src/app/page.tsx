"use client";

import { useEffect, useState } from "react";
import { ConversationConsole } from "@/components/ConversationConsole";
import { DeviceTopology } from "@/components/DeviceTopology";
import { KnowledgeExplorer } from "@/components/KnowledgeExplorer";
import { PipelineBar } from "@/components/PipelineBar";
import { SidebarNav, type WorkspaceView } from "@/components/SidebarNav";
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
    setAssistantWake,
    sendDeviceCommand,
  } = useVoxIoT();

  const [activeView, setActiveView] = useState<WorkspaceView>("console");
  const [knowledgeTarget, setKnowledgeTarget] = useState<string | null>(null);

  // Studio keyboard ergonomics: Esc = Barge-In STOP, 1/2/3 = Switch view when not typing
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        void triggerInterrupt();
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || e.metaKey || e.ctrlKey || e.altKey) {
        return;
      }
      if (e.key === "1") setActiveView("console");
      if (e.key === "2") setActiveView("hardware");
      if (e.key === "3") setActiveView("knowledge");
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [triggerInterrupt]);

  const handleOpenKnowledgeFile = (relPath: string) => {
    setKnowledgeTarget(relPath);
    setActiveView("knowledge");
  };

  return (
    <div className="flex min-h-screen flex-col bg-chassis-950 text-zinc-200 lg:h-screen lg:flex-row lg:overflow-hidden">
      <SidebarNav
        activeView={activeView}
        onSelectView={setActiveView}
        audioRouteMode={snapshot.audio_route_mode}
        onSetAudioRoute={setAudioRoute}
        connected={connected}
        devices={snapshot.devices}
      />

      <div className="flex min-w-0 flex-1 flex-col lg:overflow-hidden">
        <PipelineBar
          pipeline={snapshot.pipeline}
          onInterrupt={triggerInterrupt}
          onToggleWake={setAssistantWake}
        />

        {errorMsg && (
          <div className="border-b border-red-500/30 bg-red-500/10 px-5 py-2 font-mono text-xs text-red-300">
            {errorMsg}
          </div>
        )}

        <main className="min-h-0 flex-1 overflow-hidden">
          {activeView === "console" && (
            <div className="grid h-full grid-cols-1 lg:grid-cols-12">
              <div className="min-h-0 lg:col-span-8">
                <ConversationConsole
                  turns={snapshot.recent_turns}
                  streamingText={streamingText}
                  onSendPrompt={sendManualPrompt}
                  onOpenKnowledgeFile={handleOpenKnowledgeFile}
                />
              </div>
              <div className="min-h-0 lg:col-span-4">
                <DeviceTopology
                  devices={snapshot.devices}
                  audioRouteMode={snapshot.audio_route_mode}
                  compact
                  onToggleModule={toggleModule}
                  onDeviceCommand={sendDeviceCommand}
                />
              </div>
            </div>
          )}

          {activeView === "hardware" && (
            <DeviceTopology
              devices={snapshot.devices}
              audioRouteMode={snapshot.audio_route_mode}
              onToggleModule={toggleModule}
              onDeviceCommand={sendDeviceCommand}
              onSetAudioRoute={setAudioRoute}
            />
          )}

          {activeView === "knowledge" && (
            <KnowledgeExplorer
              gatewayHttpUrl={gatewayHttpUrl}
              initialPath={knowledgeTarget}
            />
          )}
        </main>
      </div>
    </div>
  );
}
