import os
from functools import lru_cache

from pydantic import BaseModel, Field


class Settings(BaseModel):
    database_url: str = "sqlite:///./hub.db"
    demo_analyst_token: str = ""
    demo_manager_token: str = ""
    mcp_signing_key: str = ""
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    knowledge_semantic_enabled: bool = False
    knowledge_embedding_api_key: str = ""
    knowledge_embedding_base_url: str = ""
    knowledge_embedding_model: str = Field(default="text-embedding-3-small", min_length=1, max_length=128)
    knowledge_embedding_dimensions: int = Field(default=512, ge=1, le=2000)
    knowledge_embedding_timeout: float = Field(default=3.0, gt=0, le=30)
    knowledge_semantic_min_similarity: float = Field(default=0.65, gt=0, le=1)
    public_demo_mode: bool = False
    demo_cookie_secure: bool = True
    demo_cookie_path: str = "/"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(**{key: os.getenv(key.upper(), field.default) for key, field in cls.model_fields.items()})


@lru_cache
def settings() -> Settings:
    return Settings.from_env()
