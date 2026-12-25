from __future__ import annotations

import math
import struct

from voxiot_bridge.esp32_serial import (
    AUDIO_FRAME_BYTES,
    AUDIO_SYNC_0,
    AUDIO_SYNC_1,
    ESP32_USB_IDS,
    pack_pcm_frame,
)
from voxiot_bridge.vad import AdaptiveVAD, pcm16_rms


def _make_sine_frame(freq: float, amp: int, samples: int = 320, sr: int = 16000) -> bytes:
    vals = [int(amp * math.sin(2.0 * math.pi * freq * (i / sr))) for i in range(samples)]
    return struct.pack(f"<{samples}h", *vals)


def _make_silence_frame(samples: int = 320) -> bytes:
    return b"\x00\x00" * samples


def test_adaptive_vad_speech_lifecycle() -> None:
    vad = AdaptiveVAD(
        frame_ms=20,
        sensitivity=2,
        pre_roll_ms=60,
        silence_hangover_ms=60,
        min_speech_frames=2,
    )
    silence = _make_silence_frame()
    voice = _make_sine_frame(freq=300.0, amp=6000)

    assert pcm16_rms(silence) == 0.0
    assert pcm16_rms(voice) > 0.1

    # Silence frames do not trigger speech
    d0 = vad.process_frame(silence)
    assert d0.state == "silence"

    # Two voiced frames trigger speech_start including pre-roll
    d1 = vad.process_frame(voice)
    assert d1.state == "silence"
    d2 = vad.process_frame(voice)
    assert d2.state == "speech_start"
    assert len(d2.frames_to_send) >= 2
    assert vad.is_speaking is True

    # Continued speech stays speaking
    d3 = vad.process_frame(voice)
    assert d3.state == "speaking"

    # Hangover silence frames eventually emit speech_end
    states = [vad.process_frame(silence).state for _ in range(3)]
    assert "speech_end" in states
    assert vad.is_speaking is False


def test_known_cp2102_usb_vid_pid_registered() -> None:
    assert (0x10C4, 0xEA60) in ESP32_USB_IDS


def test_pack_pcm_frame_header_and_payload() -> None:
    pcm = _make_sine_frame(freq=440.0, amp=4000)
    assert len(pcm) == AUDIO_FRAME_BYTES
    packet = pack_pcm_frame(pcm)
    assert len(packet) == 4 + AUDIO_FRAME_BYTES
    assert packet[0] == AUDIO_SYNC_0
    assert packet[1] == AUDIO_SYNC_1
    length = struct.unpack("<H", packet[2:4])[0]
    assert length == AUDIO_FRAME_BYTES
    assert packet[4:] == pcm
