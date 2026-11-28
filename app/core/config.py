from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "TrustCircle API"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    frontend_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    database_url: str = "sqlite:///./trustcircle.db"
    jwt_secret: str = "local-development-only-change-this-secret"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    indicator_hmac_key: str = "local-development-only-change-this-hmac-key"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    outbox_max_attempts: int = 10
    threat_intel_provider: str = "mock"
    urlhaus_auth_key: str | None = None
    threat_intel_cache_minutes: int = 360
    threat_intel_timeout_seconds: float = 5.0
    threat_intel_max_domains: int = 10
    mock_threat_domains: str = ""
    elasticsearch_url: str = "http://localhost:9200"
    elasticsearch_index: str = "trustcircle-reports-v1"
    elasticsearch_timeout_seconds: float = 3.0
    elasticsearch_api_key: str | None = None
    ai_provider: str = "disabled"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    ai_timeout_seconds: float = 15.0
    embedding_provider: str = "disabled"
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_timeout_seconds: float = 15.0
    embedding_similarity_threshold: float = Field(default=0.82, ge=-1.0, le=1.0)
    embedding_neighbor_limit: int = Field(default=20, ge=1, le=500)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
