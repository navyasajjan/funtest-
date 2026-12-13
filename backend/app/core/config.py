"""Settings, read once from the environment and backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = "postgresql://funtest:funtest@127.0.0.1:5433/funtest"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    runs_dir: Path = BACKEND_DIR / "runs"
    secrets_dir: Path = BACKEND_DIR / "secrets"
    secret_key: str = ""  # Fernet key; logins can't be saved without it
    groq_api_key: str = ""  # optional AI help; empty means AI stays off
    groq_model: str = "qwen/qwen3.8-27b"  # must accept images and JSON-schema output (checked live 2026-12-13)
    otp_wait_s: float = 300.0  # how long a login waits for a person to type the code
    heartbeat_s: float = 10.0
    stale_after_s: float = 120.0  # a running job silent this long is marked error

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
