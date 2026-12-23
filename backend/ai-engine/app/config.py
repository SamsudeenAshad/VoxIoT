from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """ENV-driven configuration for VoxIoT AI Engine."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server & Gateway
    ai_engine_host: str = Field(default="0.0.0.0", alias="AI_ENGINE_HOST")
    ai_engine_port: int = Field(default=8000, alias="AI_ENGINE_PORT")
    gateway_ws_url: str = Field(default="ws://localhost:8080/ws/ai", alias="GATEWAY_WS_URL")
    connect_gateway: bool = Field(default=True, alias="AI_CONNECT_GATEWAY")

    # STT Provider (ENV key #1)
    stt_provider: Literal["deepgram", "openai", "groq", "mock"] = Field(
        default="deepgram", alias="STT_PROVIDER"
    )
    stt_api_key: str = Field(default="", alias="STT_API_KEY")
    stt_model: str = Field(default="nova-3", alias="STT_MODEL")
    stt_language: str = Field(default="en", alias="STT_LANGUAGE")

    # LLM Provider (ENV key #2)
    llm_provider: Literal[
        "gemini", "openai", "anthropic", "groq", "openai_compatible", "mock"
    ] = Field(default="gemini", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="gemini-2.5-flash", alias="LLM_MODEL")
    llm_base_url: str = Field(default="", alias="LLM_BASE_URL")
    llm_temperature: float = Field(default=0.6, alias="LLM_TEMPERATURE")

    # TTS Provider (ENV key #3)
    tts_provider: Literal["elevenlabs", "openai", "deepgram", "mock"] = Field(
        default="elevenlabs", alias="TTS_PROVIDER"
    )
    tts_api_key: str = Field(default="", alias="TTS_API_KEY")
    tts_voice_id: str = Field(default="JBFqnCBsd6RMkjVDRZzb", alias="TTS_VOICE_ID")
    tts_model: str = Field(default="eleven_flash_v2_5", alias="TTS_MODEL")
    tts_sample_rate: int = Field(default=16000, alias="TTS_SAMPLE_RATE")

    # Knowledge Base (OKF) & Optional PGVector RAG
    okf_knowledge_dir: Path = Field(default=Path("./knowledge"), alias="OKF_KNOWLEDGE_DIR")
    rag_enabled: bool = Field(default=False, alias="RAG_ENABLED")
    database_url: str = Field(default="", alias="DATABASE_URL")
    local_state_db: Path = Field(
        default=Path("./data/voxiot_state.sqlite3"), alias="LOCAL_STATE_DB"
    )

    # Audio settings
    audio_sample_rate: int = Field(default=16000, alias="AUDIO_SAMPLE_RATE")

    # Wake / Sleep Voice Mode ("Hi Udo" / "Bye Udo")
    wake_word_enabled: bool = Field(default=False, alias="WAKE_WORD_ENABLED")
    wake_word_name: str = Field(default="udo", alias="WAKE_WORD_NAME")
    wake_start_awake: bool = Field(default=False, alias="WAKE_START_AWAKE")

    def effective_stt_provider(self) -> str:
        if self.stt_provider != "mock" and not self.stt_api_key.strip():
            return "mock"
        return self.stt_provider

    def effective_llm_provider(self) -> str:
        if self.llm_provider != "mock" and not self.llm_api_key.strip():
            return "mock"
        return self.llm_provider

    def effective_tts_provider(self) -> str:
        if self.tts_provider != "mock" and not self.tts_api_key.strip():
            return "mock"
        return self.tts_provider


def get_settings() -> Settings:
    return Settings()
