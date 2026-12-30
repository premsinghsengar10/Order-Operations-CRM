from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    app_name: str = "Order Operations Platform"
    api_prefix: str = "/api/v1"
    database_url: str = "postgresql+asyncpg://orderops:orderops_local_only@localhost:5432/orderops"
    redis_url: str = "redis://localhost:6379/0"
    jwt_signing_key: str = "development-only-change-me"
    log_level: str = "INFO"

    @model_validator(mode="after")
    def require_production_secret(self):
        if self.app_env.lower() == "production" and (
            len(self.jwt_signing_key) < 32 or self.jwt_signing_key == "development-only-change-me"
        ):
            raise ValueError("JWT_SIGNING_KEY must be a unique random value of at least 32 characters in production")
        return self

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

