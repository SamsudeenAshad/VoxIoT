from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import queue
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import websockets

from voxiot_bridge.vad import AdaptiveVAD

logger = logging.getLogger(__name__)


def make_envelope(
    event_type: str,
    source: str,
    payload: dict[str, Any],
    session_id: str = "default",
    turn_id: str = "",
) -> str:
    return json.dumps(
        {
            "type": event_type,
            "ts": datetime.now(UTC).isoformat(),
            "source": source,
            "session_id": session_id,
            "turn_id": turn_id,
            "payload": payload,
        }
    )


def query_audio_device_names() -> tuple[str, str]:
    try:
        import sounddevice as sd

        default_in, default_out = sd.default.device
        in_name = sd.query_devices(default_in)["name"] if default_in is not None and default_in >= 0 else "Default Mic"
        out_name = sd.query_devices(default_out)["name"] if default_out is not None and default_out >= 0 else "Default Speaker"
        return str(in_name), str(out_name)
    except Exception:
        return "System Microphone", "System Speaker"


class LaptopAudioBridge:
    """Streams laptop microphone PCM with VAD to Go Gateway and plays returned TTS PCM."""

    def __init__(
        self,
        gateway_ws_base: str = "ws://localhost:8080",
        device_id: str = "laptop-bridge",
        sample_rate: int = 16000,
        frame_ms: int = 20,
        vad_sensitivity: int = 2,
        barge_in_enabled: bool = True,
    ) -> None:
        self.ws_url = (
            f"{gateway_ws_base.rstrip('/')}/ws/edge?device_id={device_id}&kind=laptop_bridge"
        )
        self.device_id = device_id
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self.frame_samples = int(sample_rate * frame_ms / 1000)
        self.barge_in_enabled = barge_in_enabled

        self.vad = AdaptiveVAD(frame_ms=frame_ms, sensitivity=vad_sensitivity)
        self.mic_enabled = True
        self.speaker_enabled = True
        self._is_playing_tts = False
        self._tts_ended_at = 0.0
        self._latest_rms = 0.0
        self._stop = asyncio.Event()
        self._playback_queue: queue.Queue[bytes] = queue.Queue(maxsize=400)
        self._in_name, self._out_name = query_audio_device_names()

    def stop(self) -> None:
        self._stop.set()

    def flush_playback(self) -> None:
        while True:
            try:
                self._playback_queue.get_nowait()
            except queue.Empty:
                break
        self._is_playing_tts = False

    def _modules_payload(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "laptop_mic",
                "name": f"Laptop Mic ({self._in_name[:28]})",
                "kind": "microphone",
                "attached": True,
                "enabled": self.mic_enabled,
                "status": "online" if self.mic_enabled else "disabled",
                "details": {"sample_rate": self.sample_rate, "device": self._in_name},
            },
            {
                "id": "laptop_speaker",
                "name": f"Laptop Speaker ({self._out_name[:28]})",
                "kind": "speaker",
                "attached": True,
                "enabled": self.speaker_enabled,
                "status": "online" if self.speaker_enabled else "disabled",
                "details": {"sample_rate": self.sample_rate, "device": self._out_name},
            },
        ]

    async def run_forever(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                logger.info("Connecting Laptop Audio Bridge to %s", self.ws_url)
                async with websockets.connect(
                    self.ws_url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=2 * 1024 * 1024,
                    proxy=None,
                ) as ws:
                    backoff = 1.0
                    await self._send_hello(ws)
                    tasks = [
                        asyncio.create_task(self._heartbeat_loop(ws)),
                        asyncio.create_task(self._receive_loop(ws)),
                        asyncio.create_task(self._audio_io_loop(ws)),
                    ]
                    done, pending = await asyncio.wait(
                        tasks, return_when=asyncio.FIRST_COMPLETED
                    )
                    for t in pending:
                        t.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await t
                    for t in done:
                        if t.exception() is not None:
                            raise t.exception()  # type: ignore[misc]
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Laptop Audio Bridge disconnected (%s); retry in %.1fs", exc, backoff)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=backoff)
            backoff = min(backoff * 1.5, 8.0)

    async def _send_hello(self, ws: Any) -> None:
        msg = make_envelope(
            "device.hello",
            self.device_id,
            {
                "device_id": self.device_id,
                "name": "Laptop Audio Bridge",
                "kind": "laptop_bridge",
                "firmware_version": "0.1.0-host",
                "transport": "websocket",
                "metrics": {
                    "sample_rate": self.sample_rate,
                    "mic_device": self._in_name,
                    "speaker_device": self._out_name,
                },
                "modules": self._modules_payload(),
            },
        )
        await ws.send(msg)

    async def _heartbeat_loop(self, ws: Any) -> None:
        while not self._stop.is_set():
            await asyncio.sleep(5.0)
            msg = make_envelope(
                "device.heartbeat",
                self.device_id,
                {
                    "device_id": self.device_id,
                    "metrics": {
                        "mic_rms": round(self._latest_rms, 4),
                        "speaking_tts": self._is_playing_tts,
                        "vad_active": self.vad.is_speaking,
                    },
                    "modules": self._modules_payload(),
                },
            )
            await ws.send(msg)

    async def _receive_loop(self, ws: Any) -> None:
        async for message in ws:
            if isinstance(message, bytes):
                if self.speaker_enabled:
                    self._is_playing_tts = True
                    try:
                        self._playback_queue.put_nowait(message)
                    except queue.Full:
                        pass
                continue

            try:
                env = json.loads(message)
            except json.JSONDecodeError:
                continue

            etype = env.get("type")
            payload = env.get("payload") or {}
            if etype == "audio.flush":
                self.flush_playback()
            elif etype == "audio.stream.start":
                self._is_playing_tts = True
            elif etype == "audio.stream.end":
                self._is_playing_tts = False
                self._tts_ended_at = time.monotonic()
            elif etype == "module.toggle":
                mod_id = payload.get("module_id")
                enabled = bool(payload.get("enabled", True))
                if mod_id == "laptop_mic":
                    self.mic_enabled = enabled
                    if not enabled:
                        self.vad.reset()
                elif mod_id == "laptop_speaker":
                    self.speaker_enabled = enabled
                    if not enabled:
                        self.flush_playback()
                logger.info("Module %s set enabled=%s", mod_id, enabled)

    async def _audio_io_loop(self, ws: Any) -> None:
        try:
            import sounddevice as sd
        except Exception as exc:
            logger.error("sounddevice unavailable (%s); running headless without audio I/O", exc)
            await self._stop.wait()
            return

        loop = asyncio.get_running_loop()
        mic_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=200)
        playback_buf = bytearray()

        def input_cb(indata: Any, frames: int, time_info: Any, status: Any) -> None:
            raw = bytes(indata)
            with contextlib.suppress(asyncio.QueueFull):
                loop.call_soon_threadsafe(mic_queue.put_nowait, raw)

        def output_cb(outdata: Any, frames: int, time_info: Any, status: Any) -> None:
            needed = frames * 2  # mono int16
            while len(playback_buf) < needed:
                try:
                    playback_buf.extend(self._playback_queue.get_nowait())
                except queue.Empty:
                    break
            if len(playback_buf) >= needed:
                outdata[:] = bytes(playback_buf[:needed])
                del playback_buf[:needed]
            else:
                avail = len(playback_buf)
                if avail > 0:
                    outdata[:avail] = bytes(playback_buf)
                    playback_buf.clear()
                outdata[avail:] = b"\x00" * (needed - avail)

        active_turn_id = ""
        with (
            sd.RawInputStream(
                samplerate=self.sample_rate,
                blocksize=self.frame_samples,
                channels=1,
                dtype="int16",
                callback=input_cb,
            ),
            sd.RawOutputStream(
                samplerate=self.sample_rate,
                blocksize=self.frame_samples,
                channels=1,
                dtype="int16",
                callback=output_cb,
            ),
        ):
            logger.info(
                "Laptop Audio I/O active (%dHz mono) | Mic='%s' | Speaker='%s'",
                self.sample_rate,
                self._in_name,
                self._out_name,
            )
            while not self._stop.is_set():
                frame = await mic_queue.get()
                if not self.mic_enabled:
                    self._latest_rms = 0.0
                    continue

                decision = self.vad.process_frame(frame)
                self._latest_rms = decision.rms

                # Echo guard: keep guard active during TTS + 0.65s tail for external ESP32 speaker playback
                echo_guard_active = self._is_playing_tts or (
                    time.monotonic() - self._tts_ended_at < 0.65
                )
                if echo_guard_active and not self.vad.is_speaking:
                    continue

                if decision.state == "speech_start":
                    if echo_guard_active and decision.rms < 0.025:
                        self.vad.reset()
                        continue
                    active_turn_id = f"voice-{uuid.uuid4().hex[:8]}"
                    logger.info("Voice input started (turn=%s, rms=%.4f)", active_turn_id, decision.rms)
                    if self.barge_in_enabled and self._is_playing_tts:
                        self.flush_playback()
                        await ws.send(
                            make_envelope(
                                "barge_in",
                                self.device_id,
                                {"reason": "user_voice_barge_in"},
                                turn_id=active_turn_id,
                            )
                        )
                    await ws.send(
                        make_envelope(
                            "speech.start",
                            self.device_id,
                            {"sample_rate": self.sample_rate},
                            turn_id=active_turn_id,
                        )
                    )
                    for f in decision.frames_to_send:
                        await ws.send(f)
                elif decision.state == "speaking":
                    for f in decision.frames_to_send:
                        await ws.send(f)
                elif decision.state == "speech_end":
                    for f in decision.frames_to_send:
                        await ws.send(f)
                    logger.info("Voice input ended (turn=%s)", active_turn_id)
                    await ws.send(
                        make_envelope(
                            "speech.end",
                            self.device_id,
                            {"sample_rate": self.sample_rate},
                            turn_id=active_turn_id,
                        )
                    )
                    active_turn_id = ""
