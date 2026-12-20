"""Application configuration loaded from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Load .env file if present (local development)
load_dotenv()


def _get_env(key: str, default: Optional[str] = None) -> str:
    value = os.getenv(key, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable: {key}")
    return value


def _get_bool(key: str, default: bool = False) -> bool:
    value = os.getenv(key)
    if value is None:
        return default
    return value.lower() in ("1", "true", "yes", "on")


def _get_int(key: str, default: int) -> int:
    value = os.getenv(key)
    if value is None:
        return default
    return int(value)


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    name: str
    user: str
    password: str

    @property
    def url(self) -> str:
        # URL-encode password for special characters
        from urllib.parse import quote_plus
        pw = quote_plus(self.password)
        return f"postgresql+psycopg2://{self.user}:{pw}@{self.host}:{self.port}/{self.name}"


@dataclass(frozen=True)
class MailConfig:
    mode: str  # "mailpit" or "production"
    host: str
    port: int
    use_tls: bool
    use_ssl: bool
    username: str
    password: str
    from_address: str
    from_name: str

    def validate_local_mode(self) -> None:
        """Guard: in mailpit mode, refuse non-localhost SMTP config."""
        if self.mode == "mailpit":
            if self.host not in ("127.0.0.1", "localhost", "mailpit"):
                raise RuntimeError(
                    f"MAIL_MODE=mailpit but SMTP_HOST={self.host}. "
                    "Local development must use Mailpit (localhost:1025)."
                )
            if self.username or self.password:
                raise RuntimeError("MAIL_MODE=mailpit but SMTP credentials are set. Use empty credentials for Mailpit.")


@dataclass(frozen=True)
class InterpreterConfig:
    min_notice_days: int
    coordination_to: str
    vshesh_to: str
    vshesh_cc: str
    security_bengaluru_to: str
    security_chennai_to: str


@dataclass(frozen=True)
class AppConfig:
    secret_key: str
    flask_env: str
    timezone: str
    database: DatabaseConfig
    mail: MailConfig
    interpreter: InterpreterConfig

    # Demo-only: allow role switching via session (never enable in production)
    demo_role_switch: bool = field(default=False)


def load_config() -> AppConfig:
    """Load and validate all configuration from environment."""
    db = DatabaseConfig(
        host=_get_env("DB_HOST"),
        port=_get_int("DB_PORT", 5432),
        name=_get_env("DB_NAME"),
        user=_get_env("DB_USER"),
        password=_get_env("DB_PASSWORD"),
    )

    mail = MailConfig(
        mode=_get_env("MAIL_MODE", "mailpit"),
        host=_get_env("SMTP_HOST"),
        port=_get_int("SMTP_PORT", 1025),
        use_tls=_get_bool("SMTP_USE_TLS", False),
        use_ssl=_get_bool("SMTP_USE_SSL", False),
        username=os.getenv("SMTP_USERNAME", ""),
        password=os.getenv("SMTP_PASSWORD", ""),
        from_address=_get_env("MAIL_FROM_ADDRESS"),
        from_name=_get_env("MAIL_FROM_NAME"),
    )
    mail.validate_local_mode()

    interpreter = InterpreterConfig(
        min_notice_days=_get_int("INTERPRETER_MIN_NOTICE_DAYS", 4),
        coordination_to=_get_env("INTERPRETER_COORDINATION_TO"),
        vshesh_to=_get_env("VSHESH_TO"),
        vshesh_cc=os.getenv("VSHESH_CC", ""),
        security_bengaluru_to=_get_env("SECURITY_BENGALURU_TO"),
        security_chennai_to=_get_env("SECURITY_CHENNAI_TO"),
    )

    return AppConfig(
        secret_key=_get_env("SECRET_KEY"),
        flask_env=_get_env("FLASK_ENV", "development"),
        timezone=_get_env("APP_TIMEZONE", "Asia/Kolkata"),
        database=db,
        mail=mail,
        interpreter=interpreter,
        demo_role_switch=_get_bool("DEMO_ROLE_SWITCH", False),
    )