"""Runtime settings. Every value has a safe default; no key or .env is required (R-PLAT-01.2)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _tts_preload() -> str:
    v = os.environ.get("TTS_PRELOAD", "auto")
    return v if v != "auto" else ("en" if constrained_memory() else "en,hi,te")


def constrained_memory() -> bool:
    """True when the machine (or the Docker VM) has less than ~6 GB. The large recognizer is then loaded per use and the voices
    other than English are loaded on first use. ASR_UNLOAD_AFTER_USE=1 or 0 overrides the automatic choice."""
    mode = os.environ.get("ASR_UNLOAD_AFTER_USE", "auto").lower()
    if mode in ("1", "true", "yes"):
        return True
    if mode in ("0", "false", "no"):
        return False
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) < 6 * 1024 * 1024  # kB
    except OSError:
        pass
    return False


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "./data")))
    models_dir: Path = field(default_factory=lambda: Path(_env("MODELS_DIR", "../.models")))
    llm_base_url: str = field(default_factory=lambda: _env("LLM_BASE_URL", "http://127.0.0.1:8080"))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", ""))
    static_dir: Path = field(default_factory=lambda: Path(_env("STATIC_DIR", "../frontend/dist")))
    snapshot_dir: Path = field(default_factory=lambda: Path(_env("SNAPSHOT_DIR", "../data/snapshots")))
    auto_download: bool = field(default_factory=lambda: _env("AUTO_DOWNLOAD_MODELS", "1") != "0")
    lock_file: str = field(default_factory=lambda: _env("MODELS_LOCK", ""))
    asr_model: str = field(default_factory=lambda: _env("ASR_MODEL", "small"))
    # languages whose speech is recognised by a larger model; small failed on Hindi numbers and Telugu (docs/MODEL_EVALUATION.md)
    asr_routes: str = field(default_factory=lambda: _env("ASR_ROUTES", "hi=turbo,te=turbo"))
    # half of the CPUs this process may use (about the physical cores), like the llm container
    asr_threads: int = field(default_factory=lambda: _int("ASR_CPU_THREADS", max(1, (len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)) // 2)))
    tts_preload: str = field(default_factory=lambda: _tts_preload())
    asr_worker_timeout_s: int = field(default_factory=lambda: _int("ASR_WORKER_TIMEOUT_S", 240))
    asr_large_min_free_mb: int = field(default_factory=lambda: _int("ASR_LARGE_MIN_FREE_MB", 1700))
    llm_slots: int = field(default_factory=lambda: _int("LLM_SLOTS", 1))
    trusted_proxies: str = field(default_factory=lambda: _env("TRUSTED_PROXIES", ""))
    # visitor limits (R-SEC-03.2); raise for tests/demos behind one NAT address
    v_voice_per_min: int = field(default_factory=lambda: _int("VISITOR_VOICE_PER_MIN", 6))
    v_voice_per_hour: int = field(default_factory=lambda: _int("VISITOR_VOICE_PER_HOUR", 60))
    v_turn_per_min: int = field(default_factory=lambda: _int("VISITOR_TURN_PER_MIN", 6))
    v_turn_per_hour: int = field(default_factory=lambda: _int("VISITOR_TURN_PER_HOUR", 60))
    v_speech_per_min: int = field(default_factory=lambda: _int("VISITOR_SPEECH_PER_MIN", 6))
    v_market_per_min: int = field(default_factory=lambda: _int("VISITOR_MARKET_PER_MIN", 30))
    v_market_per_hour: int = field(default_factory=lambda: _int("VISITOR_MARKET_PER_HOUR", 300))
    v_audio_max_bytes: int = field(default_factory=lambda: _int("VISITOR_AUDIO_MAX_BYTES", 400_000))
    v_audio_max_seconds: int = field(default_factory=lambda: _int("VISITOR_AUDIO_MAX_SECONDS", 15))
    user_voice_per_min: int = field(default_factory=lambda: _int("USER_VOICE_PER_MIN", 30))
    user_turn_per_min: int = field(default_factory=lambda: _int("USER_TURN_PER_MIN", 20))
    max_tool_calls: int = 5
    turn_seconds: int = field(default_factory=lambda: _int("TURN_SECONDS", 150))
    planner_timeout_s: int = field(default_factory=lambda: _int("PLANNER_TIMEOUT_S", 90))
    pending_action_minutes: int = 60
    offer_hours: int = 48
    trade_hours: int = 24

    @property
    def app_db(self) -> Path:
        return self.data_dir / "app.db"


settings = Settings()
