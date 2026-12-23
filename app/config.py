from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "AI Customer Support Ticket Management API"
    database_url: str = "sqlite:///./tickets.db"
    secret_key: str  # required, no default
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    admin_email: str = "admin@example.com"
    admin_password: str  # required, no default
    rate_limit_per_minute: int = 20

    # Email notifications. With no SMTP_HOST they are only written to the log.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "helpdesk@example.com"

    llm_api_key: str | None = None
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "llama-3.3-70b-versatile"

    @field_validator("secret_key")
    @classmethod
    def strong_secret(cls, v: str) -> str:
        if len(v) < 32 or v.startswith(("change-this", "dev-secret")):
            raise ValueError("SECRET_KEY must be a random string of at least 32 characters")
        return v

    @field_validator("admin_password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        if not 8 <= len(v.encode()) <= 72 or v == "Admin12345":
            raise ValueError("ADMIN_PASSWORD must be 8-72 characters and not the old default")
        return v


settings = Settings()
