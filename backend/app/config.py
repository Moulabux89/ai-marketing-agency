"""Settings come from environment variables (or a .env file), never from code."""
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    # No default on purpose: the app refuses to start without a strong secret.
    secret_key: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=60, gt=0)
    login_max_attempts: int = Field(default=5, gt=0)
    login_window_seconds: int = Field(default=300, gt=0)
    # AI models to try in order, as provider/model, separated by commas.
    llm_chain: str = "mock/mock-free"
    # Ollama runs AI models on your own computer (free). Default address of its server.
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_timeout_seconds: int = Field(default=300, gt=0)  # the first call loads the model
    ollama_max_output_tokens: int = Field(default=700, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
