from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "Diamond Metrics API"
    database_url: str
    secret_key: str
    debug: bool = False

    class Config:
        env_file = ".env"

settings = Settings()