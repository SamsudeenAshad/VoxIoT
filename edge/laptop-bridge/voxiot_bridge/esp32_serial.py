from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import struct
import time
from typing import Any

import serial
import serial.tools.list_ports
import websockets

from voxiot_bridge.audio_client import make_envelope

logger = logging.getLogger(__name__)

# Known USB-UART bridge VID/PIDs commonly used on ESP32 DevKits (CP2102, CH340, Espressif USB JTAG)
ESP32_USB_IDS: set[tuple[int, int]] = {
    (0x10C4, 0xEA60),  # Silicon Labs CP2102 / CP2104
    (0x1A86, 0x7523),  # WCH CH340
    (0x1A86, 0x55D4),  # WCH CH9102
    (0x303A, 0x1001),  # Espressif USB JTAG/Serial
    (0x0403, 0x6001),  # FTDI FT232R
}

# Binary PCM frame header over USB Serial: 0xAA 0x55 <uint16 LE length> <pcm bytes>
AUDIO_SYNC_0 = 0xAA
AUDIO_SYNC_1 = 0x55
AUDIO_FRAME_BYTES = 640  # 20 ms of 16kHz 16-bit mono PCM
PCM_BYTES_PER_SEC = 32000.0
PREFILL_LEAD_SEC = 0.10  # 100 ms instant burst into ESP32's 32KB FreeRTOS jitter buffer


def pack_pcm_frame(pcm: bytes) -> bytes:
    """Wrap raw 16kHz 16-bit mono PCM bytes with the 4-byte VoxIoT USB-serial sync header."""
    if not pcm or len(pcm) > 1280:
        raise ValueError(f"PCM frame length must be 1..1280 bytes, got {len(pcm)}")
    return struct.pack("<BBH", AUDIO_SYNC_0, AUDIO_SYNC_1, len(pcm)) + pcm


def detect_esp32_port(preferred: str = "AUTO") -> str | None:
    """Return an active COM port matching preferred setting or known ESP32 USB bridges."""
    if preferred and preferred.upper() != "AUTO":
        return preferred
    for port in serial.tools.list_ports.comports():
        if port.vid is not None and port.pid is not None:
            if (port.vid, port.pid) in ESP32_USB_IDS:
                return str(port.device)
        desc = f"{port.description} {port.manufacturer or ''}".lower()
        if any(tag in desc for tag in ("cp210", "ch340", "ch910", "silicon labs", "esp32")):
            return str(port.device)
    return None


class ESP32SerialBridge:
    """Bridges USB-connected ESP32 JSON telemetry, control commands, and real-time TTS PCM audio."""

    def __init__(
        self,
        gateway_ws_base: str = "ws://localhost:8080",
        device_id: str = "esp32-main",
        serial_port: str = "AUTO",
        baudrate: int = 460800,
    ) -> None:
        self.ws_url = f"{gateway_ws_base.rstrip('/')}/ws/edge?device_id={device_id}&kind=esp32"
        self.device_id = device_id
        self.preferred_port = serial_port
        self.baudrate = baudrate
        self._stop = asyncio.Event()
        self._audio_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1024)
        self._flush_gen = 0

    def stop(self) -> None:
        self._stop.set()

    def _clear_audio_queue(self) -> None:
        self._flush_gen += 1
        while True:
            try:
                self._audio_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def run_forever(self) -> None:
        while not self._stop.is_set():
            port = detect_esp32_port(self.preferred_port)
            if not port:
                logger.info(
                    "ESP32 serial port not detected yet (waiting for COM port / CP210x driver)..."
                )
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=5.0)
                continue

            try:
                await self._bridge_port(port)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("ESP32 serial bridge error on %s (%s); retrying in 3s", port, exc)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=3.0)

    async def _bridge_port(self, port: str) -> None:
        logger.info("Opening ESP32 serial port %s @ %d baud", port, self.baudrate)
        ser = serial.Serial(port=port, baudrate=self.baudrate, timeout=0.05, write_timeout=1.0)
        write_lock = asyncio.Lock()
        self._clear_audio_queue()
        try:
            async with websockets.connect(
                self.ws_url,
                ping_interval=20,
                ping_timeout=20,
                max_size=2 * 1024 * 1024,
                proxy=None,
            ) as ws:
                await ws.send(
                    make_envelope(
                        "device.hello",
                        self.device_id,
                        {
                            "device_id": self.device_id,
                            "name": f"ESP32 Voice Node ({port})",
                            "kind": "esp32",
                            "transport": "usb_serial",
                            "metrics": {"serial_port": port, "baudrate": self.baudrate},
                            "modules": [
                                {
                                    "id": "i2s_mic",
                                    "name": "I2S Microphone (INMP441)",
                                    "kind": "microphone",
                                    "attached": False,
                                    "enabled": True,
                                    "status": "not_attached",
                                },
                                {
                                    "id": "i2s_speaker",
                                    "name": "I2S Speaker Amp (MAX98357A)",
                                    "kind": "speaker",
                                    "attached": False,
                                    "enabled": True,
                                    "status": "not_attached",
                                },
                                {
                                    "id": "onboard_led",
                                    "name": "Status LED (GPIO 2)",
                                    "kind": "led",
                                    "attached": True,
                                    "enabled": True,
                                    "status": "online",
                                },
                            ],
                        },
                    )
                )

                read_task = asyncio.create_task(self._serial_to_ws(ser, ws, port))
                write_task = asyncio.create_task(self._ws_to_serial(ser, ws, write_lock))
                audio_task = asyncio.create_task(self._audio_tx_loop(ser, write_lock))
                done, pending = await asyncio.wait(
                    [read_task, write_task, audio_task], return_when=asyncio.FIRST_COMPLETED
                )
                for t in pending:
                    t.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await t
                for t in done:
                    if t.exception() is not None:
                        raise t.exception()  # type: ignore[misc]
        finally:
            self._clear_audio_queue()
            with contextlib.suppress(Exception):
                ser.close()

    async def _serial_to_ws(self, ser: serial.Serial, ws: Any, port: str) -> None:
        while not self._stop.is_set():
            raw_line = await asyncio.to_thread(ser.readline)
            if not raw_line:
                continue
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if not line.startswith("{"):
                logger.debug("[ESP32 %s] %s", port, line)
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            etype = data.get("type")
            if etype in ("device.hello", "device.heartbeat", "speech.start", "speech.end", "barge_in"):
                payload = data.get("payload") or {}
                payload.setdefault("device_id", self.device_id)
                await ws.send(make_envelope(etype, self.device_id, payload))

    async def _ws_to_serial(
        self, ser: serial.Serial, ws: Any, write_lock: asyncio.Lock
    ) -> None:
        async for msg in ws:
            if isinstance(msg, bytes):
                if msg:
                    try:
                        self._audio_queue.put_nowait(msg)
                    except asyncio.QueueFull:
                        with contextlib.suppress(asyncio.QueueEmpty):
                            self._audio_queue.get_nowait()
                        with contextlib.suppress(asyncio.QueueFull):
                            self._audio_queue.put_nowait(msg)
                continue

            try:
                env = json.loads(msg)
            except json.JSONDecodeError:
                continue
            etype = env.get("type")
            payload = env.get("payload") or {}

            if etype == "audio.flush":
                self._clear_audio_queue()
                compact = json.dumps({"type": "audio.flush", "payload": {}}) + "\n"
                async with write_lock:
                    await asyncio.to_thread(ser.write, compact.encode("utf-8"))
                continue

            if etype == "audio.stream.end":
                with contextlib.suppress(asyncio.QueueFull):
                    self._audio_queue.put_nowait(b"")
                continue

            if etype in ("pipeline.state", "device.command", "module.toggle", "audio.route.set"):
                compact = json.dumps({"type": etype, "payload": payload}) + "\n"
                async with write_lock:
                    await asyncio.to_thread(ser.write, compact.encode("utf-8"))

    async def _audio_tx_loop(self, ser: serial.Serial, write_lock: asyncio.Lock) -> None:
        residual = bytearray()
        next_send = 0.0
        gen = self._flush_gen

        while not self._stop.is_set():
            chunk = await self._audio_queue.get()

            if self._flush_gen != gen:
                residual.clear()
                next_send = 0.0
                gen = self._flush_gen

            # End-of-stream sentinel: flush remaining samples and reset pacer
            if chunk == b"":
                if len(residual) >= 2:
                    aligned = len(residual) & ~1
                    packet = pack_pcm_frame(bytes(residual[:aligned]))
                    async with write_lock:
                        await asyncio.to_thread(ser.write, packet)
                residual.clear()
                next_send = 0.0
                continue

            residual.extend(chunk)
            while len(residual) >= AUDIO_FRAME_BYTES:
                if self._flush_gen != gen:
                    residual.clear()
                    next_send = 0.0
                    gen = self._flush_gen
                    break

                frame = bytes(residual[:AUDIO_FRAME_BYTES])
                del residual[:AUDIO_FRAME_BYTES]

                now = time.monotonic()
                if next_send == 0.0 or (now - next_send) > 0.25:
                    # Allow initial 100 ms pre-fill burst so playback starts cleanly without underrun
                    next_send = now - PREFILL_LEAD_SEC

                delay = next_send - now
                if delay > 0.002:
                    await asyncio.sleep(delay)
                    if self._flush_gen != gen:
                        residual.clear()
                        next_send = 0.0
                        gen = self._flush_gen
                        break

                packet = pack_pcm_frame(frame)
                async with write_lock:
                    await asyncio.to_thread(ser.write, packet)
                next_send += len(frame) / PCM_BYTES_PER_SEC
