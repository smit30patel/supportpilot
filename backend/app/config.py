"""App settings, read from environment variables (and a local .env file if present)."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

# The provider's current small, fast, cheap model. See DECISIONS.md.
DEFAULT_MODELS = {
    "anthropic": "claude-haiku-5-5",
    "openai": "gpt-6-luna",
    "fake": "fake-model",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://supportpilot:supportpilot@localhost:5434/supportpilot"

    llm_provider: str = "anthropic"  # anthropic | openai | fake
    llm_model: str = ""  # empty = provider default from DEFAULT_MODELS
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 3

    embedder: str = "fastembed"  # fastembed | fake
    embedding_cache_dir: str = str(Path.home() / ".cache" / "fastembed")

    acme_api_key: str = ""  # empty = the Acme API refuses every request

    # Where the agent finds the Acme API. Empty = this same server, on `port`.
    acme_base_url: str = ""
    acme_timeout_s: float = 10.0
    port: int = 8001

    samples_dir: str = str(REPO_ROOT / "samples")
    cors_origins: str = "http://localhost:3001"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, url: str) -> str:
        # Neon/Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver.
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def resolved_model(self) -> str:
        return self.llm_model or DEFAULT_MODELS.get(self.llm_provider, "")

    @property
    def acme_url(self) -> str:
        return self.acme_base_url or f"http://127.0.0.1:{self.port}"

    @property
    def cors_origin_list(self) -> list[str]:
        # Forgiving about what gets pasted into a dashboard: spaces, quotes, a trailing slash.
        origins = (o.strip().strip("'\"").strip().rstrip("/") for o in self.cors_origins.split(","))
        return [o for o in origins if o]


@lru_cache
def get_settings() -> Settings:
    return Settings()
