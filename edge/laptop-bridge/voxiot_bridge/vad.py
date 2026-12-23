from __future__ import annotations

import struct
from collections import deque
from dataclasses import dataclass


def pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute normalized RMS amplitude (0.0 - 1.0) for mono 16-bit signed LE PCM."""
    n = len(pcm_bytes) // 2
    if n == 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", pcm_bytes[: n * 2])
    energy = sum(s * s for s in samples) / n
    return min(1.0, (energy**0.5) / 32768.0)


@dataclass(slots=True)
class VADDecision:
    state: str  # silence | speech_start | speaking | speech_end
    rms: float
    frames_to_send: list[bytes]


class AdaptiveVAD:
    """Zero-C-compiler RMS Voice Activity Detector with pre-roll buffer and silence hangover."""

    def __init__(
        self,
        frame_ms: int = 20,
        sensitivity: int = 2,
        pre_roll_ms: int = 240,
        silence_hangover_ms: int = 700,
        min_speech_frames: int = 3,
    ) -> None:
        self.frame_ms = frame_ms
        # Sensitivity 1 (strict) -> 3 (sensitive, tuned for laptop internal mic arrays)
        thresholds = {1: 0.014, 2: 0.007, 3: 0.0035}
        self.base_threshold = thresholds.get(sensitivity, 0.007)
        self.noise_floor = self.base_threshold * 0.35
        self._pre_roll: deque[bytes] = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        self._hangover_limit = max(1, silence_hangover_ms // frame_ms)
        self._min_speech_frames = min_speech_frames

        self._in_speech = False
        self._speech_streak = 0
        self._silence_frames = 0

    @property
    def is_speaking(self) -> bool:
        return self._in_speech

    def reset(self) -> None:
        self._in_speech = False
        self._speech_streak = 0
        self._silence_frames = 0
        self._pre_roll.clear()

    def process_frame(self, pcm_frame: bytes) -> VADDecision:
        rms = pcm16_rms(pcm_frame)
        threshold = max(self.base_threshold, self.noise_floor * 2.4)
        voiced = rms >= threshold

        if not self._in_speech:
            self._pre_roll.append(pcm_frame)
            if voiced:
                self._speech_streak += 1
                if self._speech_streak >= self._min_speech_frames:
                    self._in_speech = True
                    self._silence_frames = 0
                    frames = list(self._pre_roll)
                    self._pre_roll.clear()
                    return VADDecision(state="speech_start", rms=rms, frames_to_send=frames)
            else:
                self._speech_streak = 0
                # Slowly adapt ambient noise floor during silence
                self.noise_floor = (0.96 * self.noise_floor) + (0.04 * rms)
            return VADDecision(state="silence", rms=rms, frames_to_send=[])

        # Currently inside an active speech segment
        if voiced:
            self._silence_frames = 0
            return VADDecision(state="speaking", rms=rms, frames_to_send=[pcm_frame])

        self._silence_frames += 1
        if self._silence_frames >= self._hangover_limit:
            self._in_speech = False
            self._speech_streak = 0
            self._silence_frames = 0
            return VADDecision(state="speech_end", rms=rms, frames_to_send=[pcm_frame])

        return VADDecision(state="speaking", rms=rms, frames_to_send=[pcm_frame])
