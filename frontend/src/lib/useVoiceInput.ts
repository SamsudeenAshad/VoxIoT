"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const GATEWAY_WS =
  process.env.NEXT_PUBLIC_GATEWAY_WS_URL || "ws://localhost:8080";

const TARGET_SAMPLE_RATE = 16000;

function downsampleToInt16(input: Float32Array, inputRate: number): Int16Array {
  if (inputRate === TARGET_SAMPLE_RATE) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]));
      out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return out;
  }

  const ratio = inputRate / TARGET_SAMPLE_RATE;
  const outLength = Math.floor(input.length / ratio);
  const out = new Int16Array(outLength);
  let offsetResult = 0;
  let offsetBuffer = 0;

  while (offsetResult < outLength) {
    const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
    let accum = 0;
    let count = 0;
    for (let i = offsetBuffer; i < nextOffsetBuffer && i < input.length; i++) {
      accum += input[i];
      count++;
    }
    const sample = count > 0 ? accum / count : 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    out[offsetResult] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    offsetResult++;
    offsetBuffer = nextOffsetBuffer;
  }
  return out;
}

export function useVoiceInput() {
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState(0);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [micError, setMicError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const turnIdRef = useRef<string>("");
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const cleanup = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    try {
      procRef.current?.disconnect();
    } catch {
      // ignore
    }
    procRef.current = null;

    if (audioCtxRef.current) {
      void audioCtxRef.current.close();
      audioCtxRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setRecording(false);
    setLevel(0);
    setElapsedSec(0);
  }, []);

  const stopRecording = useCallback(() => {
    const ws = wsRef.current;
    const turnId = turnIdRef.current;
    cleanup();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(
        JSON.stringify({
          type: "speech.end",
          ts: new Date().toISOString(),
          source: "web-mic",
          session_id: "default",
          turn_id: turnId,
          payload: { sample_rate: TARGET_SAMPLE_RATE },
        })
      );
      setTimeout(() => {
        try {
          ws.close();
        } catch {
          // ignore
        }
      }, 150);
    }
    wsRef.current = null;
  }, [cleanup]);

  const startRecording = useCallback(async () => {
    setMicError(null);
    if (recording) return;

    if (!navigator.mediaDevices?.getUserMedia) {
      setMicError("Browser microphone API unavailable (open on localhost or HTTPS).");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;

      const wsUrl = `${GATEWAY_WS.replace(/\/$/, "")}/ws/edge?device_id=web-mic&kind=web_mic`;
      const ws = new WebSocket(wsUrl);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      const turnId = `webvoice-${Date.now().toString(36)}`;
      turnIdRef.current = turnId;

      await new Promise<void>((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error("Gateway WebSocket timeout")), 4000);
        ws.onopen = () => {
          clearTimeout(timeout);
          resolve();
        };
        ws.onerror = () => {
          clearTimeout(timeout);
          reject(new Error("Unable to connect voice WebSocket to Gateway"));
        };
      });

      ws.send(
        JSON.stringify({
          type: "speech.start",
          ts: new Date().toISOString(),
          source: "web-mic",
          session_id: "default",
          turn_id: turnId,
          payload: { sample_rate: TARGET_SAMPLE_RATE },
        })
      );

      const audioCtx = new AudioContext();
      audioCtxRef.current = audioCtx;
      const source = audioCtx.createMediaStreamSource(stream);
      const processor = audioCtx.createScriptProcessor(2048, 1, 1);
      procRef.current = processor;

      processor.onaudioprocess = (ev) => {
        const floatBuf = ev.inputBuffer.getChannelData(0);
        let sumSq = 0;
        for (let i = 0; i < floatBuf.length; i++) {
          sumSq += floatBuf[i] * floatBuf[i];
        }
        const rms = Math.sqrt(sumSq / floatBuf.length);
        setLevel(Math.min(100, Math.round(rms * 420)));

        if (ws.readyState === WebSocket.OPEN) {
          const pcm16 = downsampleToInt16(floatBuf, audioCtx.sampleRate);
          ws.send(pcm16.buffer);
        }
      };

      source.connect(processor);
      processor.connect(audioCtx.destination);

      setRecording(true);
      setElapsedSec(0);
      timerRef.current = setInterval(() => {
        setElapsedSec((prev) => prev + 1);
      }, 1000);
    } catch (err) {
      cleanup();
      setMicError(err instanceof Error ? err.message : "Microphone access failed");
    }
  }, [recording, cleanup]);

  const toggleRecording = useCallback(() => {
    if (recording) {
      stopRecording();
    } else {
      void startRecording();
    }
  }, [recording, startRecording, stopRecording]);

  useEffect(() => {
    return () => {
      cleanup();
      wsRef.current?.close();
    };
  }, [cleanup]);

  return {
    recording,
    level,
    elapsedSec,
    micError,
    toggleRecording,
    stopRecording,
  };
}
