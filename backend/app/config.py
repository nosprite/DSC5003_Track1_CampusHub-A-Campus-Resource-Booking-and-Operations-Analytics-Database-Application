from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://campushub:campushub@localhost:5432/campushub"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "development-only-change-this-secret-before-deployment"
    jwt_ttl_minutes: int = 120
    cors_origins: str = "http://localhost:5173,http://localhost:8080"
    cache_ttl: int = 60
    app_env: str = "development"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    agent_mode: str = "demo"
    seed_days: int = 60

    @property
    def origins(self) -> list[str]:
        return [part.strip() for part in self.cors_origins.split(",") if part.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
