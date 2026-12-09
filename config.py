from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/ragservice",
        alias="DATABASE_URL"
    )

    # Comma-separated list of origins allowed to call the API from a browser.
    # Empty means no cross-origin access; the bundled UI is served same-origin.
    cors_origins: str = Field(default="", alias="DOCMIND_CORS_ORIGINS")

    # When true, a "Test Tenant" with the API key `test-api-key-123` is created
    # on startup. Intended for local development only.
    seed_dev_tenant: bool = Field(default=False, alias="DOCMIND_SEED_DEV_TENANT")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
