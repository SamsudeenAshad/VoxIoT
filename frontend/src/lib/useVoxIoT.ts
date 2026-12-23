"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { AudioRouteMode, Envelope, StateSnapshot } from "./types";

const GATEWAY_HTTP =
  process.env.NEXT_PUBLIC_GATEWAY_URL || "http://localhost:8080";
const GATEWAY_WS =
  process.env.NEXT_PUBLIC_GATEWAY_WS_URL || "ws://localhost:8080";

const INITIAL_SNAPSHOT: StateSnapshot = {
  audio_route_mode: "laptop_bridge",
  pipeline: {
    stage: "idle",
    detail: "Waiting for Edge Gateway connection...",
    updated_at: new Date(0).toISOString(),
    active_clients: 0,
  },
  devices: [],
  recent_turns: [],
};

export function useVoxIoT() {
  const [snapshot, setSnapshot] = useState<StateSnapshot>(INITIAL_SNAPSHOT);
  const [connected, setConnected] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let active = true;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (!active) return;
      const ws = new WebSocket(`${GATEWAY_WS.replace(/\/$/, "")}/ws/dashboard`);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!active) return;
        setConnected(true);
        setErrorMsg(null);
      };

      ws.onmessage = (event) => {
        if (!active || typeof event.data !== "string") return;
        try {
          const env: Envelope = JSON.parse(event.data);
          if (env.type === "state.snapshot") {
            setSnapshot(env.payload as unknown as StateSnapshot);
          } else if (env.type === "assistant.text.delta") {
            const delta = String(env.payload?.delta || "");
            setStreamingText((prev) => prev + delta);
          } else if (
            env.type === "assistant.text.final" ||
            env.type === "barge_in" ||
            env.type === "speech.start"
          ) {
            setStreamingText("");
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onclose = () => {
        if (!active) return;
        setConnected(false);
        retryTimer = setTimeout(connect, 2000);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();

    return () => {
      active = false;
      if (retryTimer) clearTimeout(retryTimer);
      wsRef.current?.close();
    };
  }, []);

  const toggleModule = useCallback(
    async (deviceId: string, moduleId: string, enabled: boolean) => {
      try {
        const res = await fetch(
          `${GATEWAY_HTTP}/api/devices/${encodeURIComponent(deviceId)}/modules/${encodeURIComponent(moduleId)}/toggle`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled }),
          }
        );
        if (!res.ok) throw new Error(`Toggle failed (${res.status})`);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Toggle failed");
      }
    },
    []
  );

  const setAudioRoute = useCallback(async (mode: AudioRouteMode) => {
    try {
      const res = await fetch(`${GATEWAY_HTTP}/api/audio/route`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      if (!res.ok) throw new Error(`Route switch failed (${res.status})`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Route switch failed");
    }
  }, []);

  const sendManualPrompt = useCallback(async (text: string, speak: boolean) => {
    setStreamingText("");
    const res = await fetch(`${GATEWAY_HTTP}/api/manual/prompt`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, speak, session_id: "default" }),
    });
    if (!res.ok) {
      throw new Error(`Prompt dispatch failed (${res.status})`);
    }
  }, []);

  const triggerInterrupt = useCallback(async () => {
    setStreamingText("");
    await fetch(`${GATEWAY_HTTP}/api/pipeline/interrupt`, { method: "POST" });
  }, []);

  const setAssistantWake = useCallback(async (awake: boolean) => {
    await fetch(`${GATEWAY_HTTP}/api/assistant/wake`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ awake }),
    });
  }, []);

  const sendDeviceCommand = useCallback(
    async (deviceId: string, command: string, args: Record<string, unknown> = {}) => {
      await fetch(`${GATEWAY_HTTP}/api/devices/${encodeURIComponent(deviceId)}/command`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command, args }),
      });
    },
    []
  );

  return {
    gatewayHttpUrl: GATEWAY_HTTP,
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
  };
}
