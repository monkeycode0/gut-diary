"""应用配置：全部来自环境变量，默认离线 mock 模式。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(slots=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", str(DEFAULT_DATA_DIR))).expanduser())
    analysis_mode: str = field(default_factory=lambda: os.getenv("ANALYSIS_MODE", "mock").strip().lower())
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "").strip())
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip())
    app_password: str = field(default_factory=lambda: os.getenv("APP_PASSWORD", "").strip())
    max_upload_bytes: int = field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_BYTES", str(DEFAULT_MAX_UPLOAD_BYTES)))
    )

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir).expanduser()
        if self.analysis_mode not in {"mock", "real"}:
            self.analysis_mode = "mock"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


def load_settings(data_dir: str | Path | None = None) -> Settings:
    settings = Settings()
    if data_dir is not None:
        settings.data_dir = Path(data_dir).expanduser()
    return settings
