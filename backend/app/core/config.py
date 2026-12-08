from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./deployflow_dev.db"
    jwt_secret_key: str = ""
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    redis_url: str = "redis://localhost:6379/0"
    github_app_id: str = ""
    github_private_key: str = ""
    github_webhook_secret: str = ""
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"
    storage_dir: str = "../storage"
    max_upload_mb: int = 50
    max_extracted_mb: int = 300
    max_zip_entries: int = 5000
    deploy_mode: str = "docker"  # docker | simulated | aws
    encryption_key: str = ""  # Fernet key; if empty one is derived from JWT_SECRET_KEY
    log_reset_links: bool = False  # dev only: no e-mail provider yet, so log the reset link
    reset_token_minutes: int = 60
    runner_agent_url: str = "http://host.docker.internal:8765"
    runner_agent_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
