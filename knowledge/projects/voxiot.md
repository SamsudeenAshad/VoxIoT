---
type: project
title: VoxIoT Voice Assistant
description: Low-latency full-duplex personal voice assistant bridging ESP32 and cloud AI.
tags: [iot, esp32, voice, llamaindex, go, nextjs]
status: active
---

# VoxIoT Voice Assistant

## Architecture Overview
- **Edge Gateway:** Go WebSocket hub routing binary 16kHz PCM audio and hardware telemetry.
- **AI & Memory Engine:** Python 3.12 + FastAPI + LlamaIndex with pluggable STT, LLM, and TTS providers.
- **Knowledge Base:** Google Open Knowledge Format (OKF) Markdown bundle + optional PostgreSQL `pgvector` semantic archive.
- **Mission Control:** Next.js dashboard for pipeline monitoring, device/module status inspection, and manual overrides.

## Related Concepts
- Owner: [User Profile](../profile/user.md)
- Hardware: [ESP32 Main Node](../devices/esp32-main.md)
