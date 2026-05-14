"""Single source of truth for runtime configuration.

Per project convention: model IDs are declared here and read from env.
Do not hardcode model names anywhere else in the codebase.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # MongoDB
    mongodb_uri: str = ""
    mongodb_db: str = "endboard"
    mcp_mongo_url: str = "http://localhost:7100/sse"

    # Google Cloud / Vertex AI
    google_cloud_project: str = ""
    google_cloud_location: str = "asia-northeast1"

    # TODO: confirm exact production model strings against `gcloud ai models list`.
    gemini_reasoning_model: str = "gemini-3-pro"
    gemini_tagging_model: str = "gemini-3-flash"
    embedding_model: str = "text-embedding-004"

    # External APIs
    ygoprodeck_api_base: str = "https://db.ygoprodeck.com/api/v7"

    # Server
    api_port: int = 8000


@lru_cache
def get_settings() -> Settings:
    return Settings()
