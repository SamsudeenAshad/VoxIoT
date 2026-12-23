from __future__ import annotations

import re
from dataclasses import dataclass

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Common Deepgram/Whisper phonetic variants for the short name "Udo"
_UDO_PHONETIC_ALIASES = (
    "udo",
    "oodo",
    "udu",
    "udoo",
    "yudo",
    "u do",
    "you do",
    "eudo",
    "oodu",
    "odo",
    "uto",
    "hudo",
    "udo s",
)

_WAKE_PREFIXES = ("hi", "hey", "hello", "high", "yo", "ok", "okay")
_SLEEP_PREFIXES = ("bye", "buy", "by", "goodbye", "good bye", "bye bye", "sleep", "goodnight", "good night")


@dataclass(slots=True)
class WakeDecision:
    action: str  # ignore | wake_only | wake_and_process | process | sleep
    awake: bool
    cleaned_text: str = ""


def _normalize(text: str) -> str:
    cleaned = _NON_ALNUM_RE.sub(" ", text.lower())
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


class WakeWordController:
    """State machine activating on 'Hi Udo' and sleeping on 'Bye Udo'."""

    def __init__(
        self,
        enabled: bool = True,
        wake_name: str = "udo",
        start_awake: bool = False,
    ) -> None:
        self.enabled = enabled
        self.wake_name = wake_name.strip().lower() or "udo"
        self._awake = True if not enabled else start_awake

        names = list(_UDO_PHONETIC_ALIASES) if self.wake_name == "udo" else [self.wake_name]
        # Sort longest first so multi-word aliases like "you do" match cleanly
        names_alt = "|".join(re.escape(n) for n in sorted(set(names), key=len, reverse=True))
        wake_alt = "|".join(re.escape(p) for p in _WAKE_PREFIXES)
        sleep_alt = "|".join(re.escape(p) for p in _SLEEP_PREFIXES)

        self._wake_re = re.compile(rf"\b(?:{wake_alt})\s+(?:{names_alt})\b")
        self._sleep_re = re.compile(rf"\b(?:{sleep_alt})\s+(?:{names_alt})\b")

    @property
    def awake(self) -> bool:
        return True if not self.enabled else self._awake

    def set_awake(self, awake: bool) -> bool:
        self._awake = bool(awake)
        return self.awake

    def evaluate_voice(self, transcript: str) -> WakeDecision:
        """Evaluate an STT utterance against Wake ('Hi Udo') and Sleep ('Bye Udo') rules."""
        raw = transcript.strip()
        if not raw:
            return WakeDecision(action="ignore", awake=self.awake)

        if not self.enabled:
            return WakeDecision(action="process", awake=True, cleaned_text=raw)

        norm = _normalize(raw)

        # Sleep phrase takes priority when awake
        if self._awake and self._sleep_re.search(norm):
            self._awake = False
            return WakeDecision(action="sleep", awake=False)

        # Wake phrase when sleeping (or repeated wake phrase when awake)
        wake_match = self._wake_re.search(norm)
        if not self._awake:
            if not wake_match:
                return WakeDecision(action="ignore", awake=False)
            self._awake = True
            remainder = norm[wake_match.end() :].strip()
            if len(remainder) >= 3:
                return WakeDecision(
                    action="wake_and_process",
                    awake=True,
                    cleaned_text=remainder,
                )
            return WakeDecision(action="wake_only", awake=True)

        # Already awake: if user repeats just "Hi Udo", acknowledge cleanly
        if wake_match:
            remainder = norm[wake_match.end() :].strip()
            if not remainder:
                return WakeDecision(action="wake_only", awake=True)
            return WakeDecision(action="process", awake=True, cleaned_text=raw)

        return WakeDecision(action="process", awake=True, cleaned_text=raw)
