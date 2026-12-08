from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_PACKAGE_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application configuration loaded from defaults or environment variables."""

    model_config = SettingsConfigDict(env_prefix="VOICE_EVAL_", extra="ignore")

    data_dir: Path = _PACKAGE_ROOT / "data"
    audio_dir: Path = _PACKAGE_ROOT / "data" / "audio"
    shadowing_materials_dir: Path = _PACKAGE_ROOT / "data" / "shadowing" / "materials"
    shadowing_attempts_dir: Path = _PACKAGE_ROOT / "data" / "shadowing" / "attempts"
    kokoro_models_dir: Path = _PACKAGE_ROOT / "data" / "models" / "kokoro"
    db_path: Path = _PACKAGE_ROOT / "data" / "app.db"
    whisper_model: str = "mlx-community/whisper-large-v3-turbo"
    default_llm_model: str = "qwen2.5:14b"
    ollama_base_url: str = "http://localhost:11434"
    ytdlp_cookies_file: Path | None = None

    def ensure_dirs(self) -> None:
        """Create required data, audio, shadowing, model, and database parent directories."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.shadowing_materials_dir.mkdir(parents=True, exist_ok=True)
        self.shadowing_attempts_dir.mkdir(parents=True, exist_ok=True)
        self.kokoro_models_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
