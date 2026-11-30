from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    database_url: str = "postgresql+psycopg://manwear:CHANGE_ME@db:5432/manwear"
    jwt_secret: str = "CHANGE_ME"
    jwt_access_minutes: int = 30
    jwt_refresh_days: int = 7
    ai_enabled: bool = False
    ai_base_url: str = "https://api.deepseek.com"
    ai_api_key: str = ""
    ai_model: str = "deepseek-chat"
    ai_daily_summary_time: str = "07:00"
    tz: str = "Asia/Tehran"
    # فقط برای seed اولیه؛ هرگز در کد نوشته نمی‌شود
    admin_username: str = ""
    admin_password: str = ""


settings = Settings()
