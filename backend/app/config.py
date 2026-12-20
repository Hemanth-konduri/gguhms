"""Settings, read from environment variables (see .env.example)."""

import os
from urllib.parse import urlsplit


def _bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes")


class Settings:
    environment = os.getenv("APP_ENV", "production")
    database_url: str = os.getenv("DATABASE_URL", "postgresql+psycopg://hostel:hostel@localhost:5432/hostel")
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-only-change-me")
    otp_secret: str = os.getenv("OTP_SECRET", "dev-only-change-me-too")
    access_minutes: int = int(os.getenv("ACCESS_TOKEN_MINUTES", "15"))
    refresh_days: int = int(os.getenv("REFRESH_TOKEN_DAYS", "30"))
    otp_ttl_seconds: int = int(os.getenv("OTP_TTL_SECONDS", "300"))
    otp_max_attempts: int = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))
    otp_max_requests_per_15min: int = int(os.getenv("OTP_MAX_REQUESTS", "5"))
    # DEV_MODE returns the OTP in the API response so you can test without email.
    # It must be false in production.
    dev_mode: bool = _bool("DEV_MODE")
    cors_origins = tuple(
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
    )
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from: str = os.getenv("SMTP_FROM", "hostel-attendance@example.edu")

    def validate(self):
        if self.environment not in ("development", "test", "production"):
            raise RuntimeError("Invalid APP_ENV")
        if self.dev_mode and self.environment == "production":
            raise RuntimeError("Development OTP responses are forbidden in production")
        if not (
            1 <= self.access_minutes <= 30
            and 1 <= self.refresh_days <= 30
            and 30 <= self.otp_ttl_seconds <= 600
            and 1 <= self.otp_max_attempts <= 5
            and 1 <= self.otp_max_requests_per_15min <= 10
        ):
            raise RuntimeError("Unsafe authentication limits")
        for secret in (self.jwt_secret, self.otp_secret):
            if (
                len(secret.strip()) < 32
                or len(set(secret)) < 12
                or secret.lower().startswith(("dev-only", "replace", "change"))
            ):
                raise RuntimeError("Generate two independent random secrets of at least 32 characters")
        if self.jwt_secret == self.otp_secret:
            raise RuntimeError("JWT and OTP keys must be different")
        if not self.dev_mode and (
            not self.smtp_host.strip()
            or "@" not in self.smtp_from
            or self.smtp_from.endswith("@example.edu")
            or bool(self.smtp_user) != bool(self.smtp_password)
        ):
            raise RuntimeError("Configure SMTP and a sender address")
        if self.environment == "production":
            if not self.cors_origins or "hostel:hostel@" in self.database_url:
                raise RuntimeError("Configure production database credentials and allowed origins")
            for origin in self.cors_origins:
                parsed = urlsplit(origin)
                if (
                    not parsed.hostname
                    or "*" in origin
                    or parsed.username
                    or origin != "https://" + parsed.netloc
                ):
                    raise RuntimeError("Use exact HTTPS origins only")


settings = Settings()
