from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "Diamond Metrics API"
    database_url: str
    secret_key: str
    debug: bool = False
    search_backend: str = "postgres"
    data_provider: str = "mlb"
    reference_stats_enabled: bool = False
    active_season: int = 2026
    auth_access_minutes: int = Field(default=15, gt=0)
    auth_session_days: int = Field(default=30, gt=0)
    auth_login_identifier_limit: int = Field(default=10, gt=0)
    auth_login_ip_limit: int = Field(default=100, gt=0)
    auth_register_ip_limit: int = Field(default=10, gt=0)
    auth_login_account_limit: int = Field(default=20, gt=0)
    auth_refresh_account_limit: int = Field(default=120, gt=0)
    auth_refresh_session_limit: int = Field(default=60, gt=0)
    auth_refresh_ip_limit: int = Field(default=600, gt=0)
    auth_browser_origins: list[str] = ["http://localhost:8081", "http://127.0.0.1:8081"]
    auth_cookie_secure: bool = True

    class Config:
        env_file = ".env"


settings = Settings()
