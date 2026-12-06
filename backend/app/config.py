from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# always read backend/.env, no matter which folder uvicorn is started from
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", str(ENV_PATH)), env_file_encoding="utf-8-sig", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    stream_answers: bool = False  # streaming can drop on some networks; default is one reliable call
    gemini_answer_model: str = ""  # optional stronger model just for chat answers
    full_context_chars: int = 60000  # videos up to this size are sent whole to the LLM (most accurate)
    gemini_fallback_models: str = ""  # comma separated; auto-discovered if all fail
    jwt_secret: str = "dev-secret-change-me"
    jwt_expire_minutes: int = 120
    database_url: str = "sqlite:///./app.db"
    cors_origins: str = "http://localhost:5173"
    chroma_path: str = "./chroma_data"

    @field_validator("gemini_api_key", "gemini_model", mode="before")
    @classmethod
    def _clean(cls, v):
        return str(v).strip().strip("\"'") if v is not None else v


settings = Settings()
