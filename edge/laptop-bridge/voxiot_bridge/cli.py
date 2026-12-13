from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from voxiot_bridge.audio_client import LaptopAudioBridge
from voxiot_bridge.esp32_serial import ESP32SerialBridge, detect_esp32_port

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def list_devices() -> None:
    print("=== Detected ESP32 Serial Port ===")
    print("COM Port:", detect_esp32_port("AUTO") or "None (check USB cable / CP210x driver)")
    print("\n=== Audio Devices ===")
    try:
        import sounddevice as sd

        print(sd.query_devices())
    except Exception as exc:
        print(f"Unable to query audio devices: {exc}")


async def run_bridges(args: argparse.Namespace) -> None:
    gateway_ws = args.gateway or os.getenv("NEXT_PUBLIC_GATEWAY_WS_URL", "ws://localhost:8080")
    sample_rate = int(os.getenv("AUDIO_SAMPLE_RATE", "16000"))
    frame_ms = int(os.getenv("AUDIO_FRAME_MS", "20"))
    vad_sens = int(os.getenv("VAD_SENSITIVITY", "2"))
    barge_in = os.getenv("BARGE_IN_ENABLED", "true").lower() == "true"
    serial_port = args.serial_port or os.getenv("ESP32_SERIAL_PORT", "AUTO")
    baud = int(os.getenv("ESP32_SERIAL_BAUD", "115200"))

    tasks: list[asyncio.Task[None]] = []
    if not args.no_audio:
        audio_bridge = LaptopAudioBridge(
            gateway_ws_base=gateway_ws,
            sample_rate=sample_rate,
            frame_ms=frame_ms,
            vad_sensitivity=vad_sens,
            barge_in_enabled=barge_in,
        )
        tasks.append(asyncio.create_task(audio_bridge.run_forever()))

    if not args.no_esp32:
        serial_bridge = ESP32SerialBridge(
            gateway_ws_base=gateway_ws,
            serial_port=serial_port,
            baudrate=baud,
        )
        tasks.append(asyncio.create_task(serial_bridge.run_forever()))

    if not tasks:
        return
    await asyncio.gather(*tasks)


def main() -> None:
    repo_env = Path(__file__).resolve().parents[3] / ".env"
    if repo_env.exists():
        load_dotenv(repo_env)

    parser = argparse.ArgumentParser(description="VoxIoT Laptop Audio & ESP32 Serial Bridge")
    parser.add_argument("--gateway", help="Gateway WebSocket URL (default: ws://localhost:8080)")
    parser.add_argument("--serial-port", help="ESP32 COM port or AUTO")
    parser.add_argument("--list-devices", action="store_true", help="List audio & serial devices")
    parser.add_argument("--no-audio", action="store_true", help="Disable laptop mic/speaker bridge")
    parser.add_argument("--no-esp32", action="store_true", help="Disable ESP32 USB serial bridge")
    args = parser.parse_args()

    if args.list_devices:
        list_devices()
        return

    try:
        asyncio.run(run_bridges(args))
    except KeyboardInterrupt:
        print("\nVoxIoT bridge stopped.")


if __name__ == "__main__":
    main()
