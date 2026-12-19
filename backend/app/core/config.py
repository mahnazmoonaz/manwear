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
    ai_max_asks_per_hour: int = 30
    # حداقل داده برای تحلیل‌های آماری؛ کمتر از این، پیشنهادی ساخته نمی‌شود و دلیلش گفته می‌شود
    ai_min_history_days: int = 90
    ai_min_weeks: int = 8
    ai_min_orders: int = 30
    ai_anomaly_z: float = 3.0
    ai_reorder_lead_days: int = 14
    ai_delay_prob_threshold: float = 0.5
    tz: str = "Asia/Tehran"
    # production: docs غیرفعال و کلید/رمز پیش‌فرض ممنوع
    app_env: str = "development"
    # فهرست origin های مجاز (با کاما). خالی = فقط همان origin (از طریق nginx)؛ CORS فعال نمی‌شود
    cors_origins: str = ""
    # فقط وقتی API پشت nginx خودمان است true شود (IP واقعی از X-Real-IP خوانده می‌شود)
    trust_proxy: bool = False
    # محدودیت ورود ناموفق در بازهٔ login_window_seconds
    login_max_attempts_user: int = 5
    login_max_attempts_ip: int = 20
    login_window_seconds: int = 900
    # فقط برای seed اولیه؛ هرگز در کد نوشته نمی‌شود
    admin_username: str = ""
    admin_password: str = ""

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    def check_production_secrets(self) -> None:
        """در production با کلید/رمز پیش‌فرض یا ضعیف راه نمی‌افتد."""
        problems = []
        if self.jwt_secret == "CHANGE_ME" or len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET باید مقدار تصادفی حداقل ۳۲ نویسه‌ای باشد")
        if "CHANGE_ME" in self.database_url:
            problems.append("رمز دیتابیس در DATABASE_URL هنوز CHANGE_ME است")
        if "*" in self.cors_origin_list:
            problems.append("CORS_ORIGINS نباید * باشد")
        if problems:
            raise RuntimeError("تنظیمات ناامن برای production: " + "؛ ".join(problems))


settings = Settings()
