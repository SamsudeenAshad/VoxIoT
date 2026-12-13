# VoxIoT Full-Duplex Wire Protocol (v1)

All edge devices (Laptop Audio Bridge and ESP32 hardware), the AI Engine, and the Next.js Dashboard communicate with the Go Edge Gateway over WebSockets using a uniform **JSON Control + Binary PCM Audio** protocol.

## WebSocket Endpoints

| Endpoint | Client | Purpose |
| :--- | :--- | :--- |
| `/ws/edge?device_id=<id>&kind=<laptop_bridge\|esp32>` | Edge Audio / Hardware Node | Bidirectional PCM audio + device telemetry, heartbeats, LED state commands |
| `/ws/ai` | Python LlamaIndex AI Engine | Receives active-route PCM & manual prompts; streams TTS PCM + pipeline events |
| `/ws/dashboard` | Next.js Mission Control UI | Receives initial `state.snapshot` + real-time telemetry; sends manual controls |

## Binary Audio Frames

WebSocket **Binary** messages carry raw uncompressed PCM audio:
- **Sample Rate:** `16000 Hz`
- **Format:** `16-bit signed little-endian (PCM S16LE)`
- **Channels:** `1` (Mono)
- **Recommended Chunk Size:** `20 ms` (`640 bytes`) for edge capture, `40-100 ms` for TTS playback streaming.

Only audio from the currently active `audio_route_mode` (`laptop_bridge` or `esp32_i2s`) is routed into the AI Engine, and TTS PCM audio is routed back to the active audio output node.

## JSON Control Envelope

All WebSocket **Text** messages follow this JSON envelope (validated by [events.schema.json](./schemas/events.schema.json)):

```json
{
  "type": "pipeline.state",
  "ts": "2026-12-14T00:00:00Z",
  "source": "ai-engine",
  "session_id": "default",
  "turn_id": "turn_01",
  "payload": {}
}
```

## Event Types

| Type | Direction | Description |
| :--- | :--- | :--- |
| `device.hello` | Edge/AI -> Gateway | Registers node metadata, firmware version, and peripheral modules |
| `device.heartbeat` | Edge/AI -> Gateway | Periodic health telemetry (RSSI, free heap, CPU/audio level, module statuses) |
| `device.command` | Dashboard/Gateway -> Edge | Sends remote command (`reboot`, `set_led`, `ping`, `mute`, `unmute`) |
| `module.toggle` | Dashboard -> Gateway | Enables or disables a specific hardware/software module on a device |
| `audio.route.set` | Dashboard -> Gateway | Switches active voice route between `laptop_bridge` and `esp32_i2s` |
| `speech.start` | Edge -> Gateway -> AI | VAD detected start of user utterance |
| `speech.end` | Edge -> Gateway -> AI | VAD detected end of user utterance |
| `barge_in` | Edge/Dashboard -> Gateway -> All | Immediately cancels in-flight LLM/TTS generation and flushes speaker buffer |
| `manual.prompt` | Dashboard -> Gateway -> AI | Text prompt submitted manually from dashboard (optionally spoken via TTS) |
| `pipeline.state` | AI/Gateway -> Dashboard & ESP32 | Stage transition: `idle`, `listening`, `transcribing`, `retrieving`, `thinking`, `synthesizing`, `speaking`, `error` |
| `transcript.partial` | AI -> Gateway -> Dashboard | Streaming interim STT text |
| `transcript.final` | AI -> Gateway -> Dashboard | Finalized user utterance text |
| `assistant.text.delta` | AI -> Gateway -> Dashboard | Streaming LLM output tokens |
| `assistant.text.final` | AI -> Gateway -> Dashboard | Final assistant response + latency metrics |
| `knowledge.citation` | AI -> Gateway -> Dashboard | OKF Markdown concepts and/or pgvector chunks used for grounding |
| `audio.stream.start` | AI -> Gateway -> Edge & UI | Signals start of a TTS PCM stream for a turn |
| `audio.stream.end` | AI -> Gateway -> Edge & UI | Signals end of a TTS PCM stream for a turn |
| `audio.flush` | Gateway -> Edge | Instructs audio output node to drop buffered playback samples immediately |
| `state.snapshot` | Gateway -> Dashboard | Full snapshot of devices, modules, pipeline state, and audio route on connect |
