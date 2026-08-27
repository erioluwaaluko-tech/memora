"""
Application configuration.

All secrets and environment-specific values come from environment variables
(or a local .env file, never committed). Nothing here is domain-specific —
this file has no knowledge of "networking" or any seeded content.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- General ---
    app_name: str = "Memora API"
    log_level: str = "INFO"

    # --- Database ---
    database_url: str = "sqlite:///./memora.db"

    # --- AI Provider ---
    # Populated in Phase 5+ (Context Generator). Left optional now so Phase 1
    # runs with zero external dependencies.
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-6"

    # --- Demo mode ---
    # When true, AI-dependent components should prefer deterministic/canned
    # behavior over live model calls. Not used yet in Phase 1, but declared
    # early since it shapes several later components.
    demo_mode: bool = True

    # --- Seed data location ---
    seed_dir: Path = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"


settings = Settings()
