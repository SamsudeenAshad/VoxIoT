# VoxIoT

**A Low-Latency Full-Duplex Personal Voice Assistant Architecture for Edge-to-Cloud IoT Actuation**

VoxIoT is a personalized, hands-free voice assistant engineered to bridge an **ESP32 hardware node** with a containerized **Go + Python (LlamaIndex)** cloud/local stack, a **Google Open Knowledge Format (OKF)** Markdown personal knowledge base, optional **PostgreSQL `pgvector` RAG**, and a **Next.js Mission Control Dashboard**.

While your external I2S microphone and speaker modules aren't wired to the ESP32 yet, VoxIoT runs in **Laptop Audio Bridge Mode**—using your laptop's built-in microphone and speakers for full-duplex voice dialogue with Voice Activity Detection (VAD) and barge-in interruption, while simultaneously communicating with your connected ESP32 for hardware telemetry and live LED state feedback.

---

## Architecture

```text
+-----------------------------------+       +--------------------------------------+
|  Edge Layer (Dual-Mode Audio)     |       |  Containerized Backend (Docker)      |
|                                   |       |                                      |
|  [Laptop Audio Bridge (Active)]   | <---> |  [Go Edge Gateway :8080]             |
|    - Realtek Mic (Adaptive VAD)   |  WS   |    - Full-duplex binary PCM router   |
|    - Realtek Speaker (Streaming)  | (PCM) |    - Device & Module Registry        |
|    - ESP32 USB Serial Bridge      |       |    - Barge-in & audio route control  |
|                                   |       |                |                     |
|  [ESP32 Module (CP2102)]          | <---> |                v                     |
|    - Telemetry + GPIO 2 LED       |       |  [Python 3.12 AI Engine :8000]       |
|    - Ready for INMP441 + MAX98357A|       |    - LlamaIndex orchestration        |
+-----------------------------------+       |    - ENV STT / LLM / TTS adapters    |
                                            |    - OKF v0.3 Knowledge Base (.md)   |
+-----------------------------------+       |    - Optional Postgres pgvector RAG  |
|  Next.js Mission Control (:3000)  | <---> +--------------------------------------+
|    - Live Pipeline Progress       |
|    - Clickable Device Inspector   |
|    - Manual Override & OKF Editor |
+-----------------------------------+
```

---

## Quick Start (Docker + Windows Host Bridge)

### 1. Configure `.env` (Provide Your 3 API Keys)

Copy `.env.example` to `.env` and enter your **STT**, **LLM**, and **TTS** API keys:

```powershell
Copy-Item .env.example .env
```

Default presets (every provider can be swapped purely via `.env`):

| Capability | Default Provider | Supported Providers | ENV Key |
| :--- | :--- | :--- | :--- |
| **STT** | `deepgram` (`nova-3`) | `deepgram`, `openai`, `groq`, `mock` | `STT_API_KEY` |
| **LLM** | `gemini` (`gemini-2.5-flash`) | `gemini`, `openai`, `anthropic`, `groq`, `openai_compatible`, `mock` | `LLM_API_KEY` |
| **TTS** | `elevenlabs` (`eleven_flash_v2_5`) | `elevenlabs`, `openai`, `deepgram`, `mock` | `TTS_API_KEY` |

> **No API keys yet?** Leave the keys blank — VoxIoT automatically falls back to deterministic local `mock` adapters (including synthesized audio chimes) so you can test the full voice pipeline, dashboard, and OKF memory immediately.

### 2. Start Everything with One Command

Make sure **Docker Desktop** is running, then execute:

```powershell
.\scripts\start-voxiot.ps1
```

This builds and starts:
- **PostgreSQL 16 + `pgvector`** (`localhost:5432`)
- **Go Edge Gateway** (`http://localhost:8080`)
- **Python LlamaIndex AI Engine** (`http://localhost:8000`)
- **Next.js Mission Control Dashboard** (`http://localhost:3000`)
- **Native Windows Laptop Audio & ESP32 Serial Bridge** (captures your laptop mic via VAD, streams audio to the Dockerized gateway, plays TTS on your laptop speaker, and auto-detects your ESP32 COM port)

---

## Knowledge Base & Personalized Context Memory

VoxIoT implements a **3-Tier Hybrid Memory Architecture**:

1. **In-Session Conversational Memory:** Managed via LlamaIndex `ChatMemoryBuffer` for low-latency dialogue continuity.
2. **Canonical OKF Knowledge Base (`knowledge/`):** Structured strictly per **Google's Open Knowledge Format (`okf.md` v0.3)**:
   - `knowledge/index.md` — Progressive-disclosure root index (`okf_version: "0.3"`).
   - `knowledge/profile/` — User profile & assistant voice persona.
   - `knowledge/daily/` — Auto-maintained daily logs, reminders, and notes.
   - `knowledge/projects/` & `knowledge/devices/` — Linked concepts forming a navigable Markdown graph.
   - `knowledge/log.md` — Chronological ISO-dated audit trail of every automated and manual memory update.
   - Saying *"Remind me to..."* or *"Remember that..."* automatically updates today's OKF `.md` file and `log.md`.
3. **Optional PostgreSQL `pgvector` Semantic Archive (`RAG_ENABLED=true`):** Indexes conversation history and OKF concepts into `pgvector` for semantic long-term recall, with automatic fallback to local SQLite (`data/voxiot_state.sqlite3`) when disabled.

---

## ESP32 Setup & Hardware Expansion

- See [docs/HARDWARE_WIRING.md](./docs/HARDWARE_WIRING.md) for:
  - Installing the Silicon Labs **CP210x** Windows driver for your ESP32 (`VID_10C4&PID_EA60`)
  - Flashing firmware with `.\scripts\flash-esp32.ps1`
  - Wiring **INMP441 I2S Mic** + **MAX98357A I2S Amp** when ready to switch from Laptop Audio to pure ESP32 hardware audio

---

## CI/CD Workflows (GitHub Actions)

- **[`.github/workflows/ci.yml`](./.github/workflows/ci.yml):** Runs on every PR and push to `main`:
  - Wire protocol JSON schema validation
  - Go Edge Gateway (`go vet`, `go test -race`, binary build)
  - Python AI Engine (`ruff`, OKF v0.3 conformance check, full `pytest` suite including WebSocket E2E)
  - Laptop Bridge (`ruff`, `pytest`)
  - ESP32 PlatformIO firmware compilation (`pio run -e esp32dev`)
  - Next.js Dashboard (`tsc --noEmit`, `eslint`, `next build`)
  - Multi-service `docker compose build` verification
- **[`.github/workflows/cd.yml`](./.github/workflows/cd.yml):** Publishes `voxiot-gateway`, `voxiot-ai-engine`, and `voxiot-frontend` images to **GitHub Container Registry (`ghcr.io`)** on merges to `main` and attaches compiled ESP32 `firmware.bin` artifacts on `v*` tags.
