import os
import secrets
from pathlib import Path
from typing import Dict, Optional, Set

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent


def _load_env_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_env_file(BASE_DIR / ".env")
_load_env_file(ROOT_DIR / ".env")


def _get_session_secret() -> str:
    env_secret = os.getenv("UEC_SESSION_SECRET", "").strip()
    if env_secret:
        return env_secret
    secret_file = BASE_DIR / ".dev_secret"
    if secret_file.is_file():
        saved = secret_file.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    generated = secrets.token_urlsafe(32)
    secret_file.write_text(generated, encoding="utf-8")
    return generated


def _clean_env_val(*names: str) -> str:
    """Return the first non-empty env value that is not a null/none placeholder."""
    for name in names:
        raw = (os.getenv(name) or "").strip()
        if raw and raw.lower() not in ("null", "none", "undefined"):
            return raw
    return ""


class Settings:
    def __init__(self) -> None:
        self.firebase_api_key: str = os.getenv("UEC_FIREBASE_API_KEY", "").strip()
        self.firebase_auth_domain: str = os.getenv("UEC_FIREBASE_AUTH_DOMAIN", "").strip()
        self.firebase_project_id: str = os.getenv("UEC_FIREBASE_PROJECT_ID", "").strip()
        self.firebase_storage_bucket: str = os.getenv("UEC_FIREBASE_STORAGE_BUCKET", "").strip()
        self.firebase_messaging_sender_id: str = os.getenv("UEC_FIREBASE_MESSAGING_SENDER_ID", "").strip()
        self.firebase_app_id: str = os.getenv("UEC_FIREBASE_APP_ID", "").strip()

        sa_path_raw = os.getenv("UEC_FIREBASE_SERVICE_ACCOUNT_PATH", str(BASE_DIR / "serviceAccountKey.json")).strip()
        sa_path = Path(sa_path_raw)
        if not sa_path.is_absolute():
            sa_path = ROOT_DIR / sa_path
        self.firebase_service_account_path: Path = sa_path
        self.firebase_service_account_json: str = os.getenv("UEC_FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()

        admin_raw = os.getenv("UEC_ADMIN_EMAILS", "uniteesportscommunity@gmail.com")
        self.admin_emails: Set[str] = {
            e.strip().lower() for e in admin_raw.split(",") if e.strip()
        }

        self.session_secret: str = _get_session_secret()
        self.session_cookie_name: str = "uec_session"
        self.session_max_age: int = 60 * 60 * 24 * 14
        is_render = os.getenv("RENDER", "").strip().lower() == "true"

        cookie_secure_env = os.getenv("UEC_COOKIE_SECURE")
        if cookie_secure_env is None:
            self.cookie_secure: bool = is_render
        else:
            self.cookie_secure = cookie_secure_env.strip().lower() in ("1", "true", "yes")

        samesite_default = "none" if is_render else "lax"
        samesite_raw = os.getenv("UEC_COOKIE_SAMESITE", samesite_default).strip().lower()
        self.cookie_samesite: str = samesite_raw if samesite_raw in ("lax", "strict", "none") else samesite_default

        serve_frontend_env = os.getenv("UEC_SERVE_FRONTEND")
        if serve_frontend_env is None:
            self.serve_frontend: bool = not is_render
        else:
            self.serve_frontend = serve_frontend_env.strip().lower() not in ("0", "false", "no")

        self.db_backend: str = os.getenv("UEC_DB_BACKEND", "auto").strip().lower()
        self.db_path: Path = Path(os.getenv("UEC_DB_PATH", str(BASE_DIR / "uec.db")))
        self.frontend_dir: Path = Path(os.getenv("UEC_FRONTEND_DIR", str(ROOT_DIR / "frontend")))
        origins_raw = os.getenv(
            "UEC_ALLOW_ORIGINS",
            "https://uec.pages.dev,http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5500,http://localhost:5500",
        )
        self.allow_origins = [o.strip().rstrip("/") for o in origins_raw.split(",") if o.strip()]
        self.allow_origin_regex: Optional[str] = (
            os.getenv("UEC_ALLOW_ORIGIN_REGEX", r"^https://([a-z0-9-]+\.)?uec\.pages\.dev$").strip() or None
        )

        self.razorpay_key_id: str = _clean_env_val("UEC_RAZORPAY_KEY_ID", "RAZORPAY_KEY_ID")
        self.razorpay_key_secret: str = _clean_env_val("UEC_RAZORPAY_KEY_SECRET", "RAZORPAY_KEY_SECRET")

        self.room_encryption_key: str = os.getenv("UEC_ROOM_ENCRYPTION_KEY", "").strip()
        self.whatsapp_access_token: str = (
            os.getenv("UEC_WHATSAPP_ACCESS_TOKEN") or os.getenv("WHATSAPP_ACCESS_TOKEN") or ""
        ).strip()
        self.whatsapp_phone_number_id: str = (
            os.getenv("UEC_WHATSAPP_PHONE_NUMBER_ID") or os.getenv("WHATSAPP_PHONE_NUMBER_ID") or ""
        ).strip()
        self.whatsapp_template_name: str = (
            os.getenv("UEC_WHATSAPP_TEMPLATE_NAME") or os.getenv("WHATSAPP_TEMPLATE_NAME") or ""
        ).strip()
        self.whatsapp_template_lang: str = (
            os.getenv("UEC_WHATSAPP_TEMPLATE_LANG") or os.getenv("WHATSAPP_TEMPLATE_LANG") or "en"
        ).strip() or "en"
        self.whatsapp_default_country_code: str = (
            os.getenv("UEC_WHATSAPP_DEFAULT_COUNTRY_CODE") or "91"
        ).strip().lstrip("+") or "91"
        self.whatsapp_webhook_url: str = (
            os.getenv("UEC_WHATSAPP_WEBHOOK_URL") or os.getenv("WHATSAPP_WEBHOOK_URL") or ""
        ).strip()
        self.whatsapp_webhook_secret: str = (
            os.getenv("UEC_WHATSAPP_WEBHOOK_SECRET") or os.getenv("WHATSAPP_WEBHOOK_SECRET") or ""
        ).strip()
        self.google_sheet_id: str = _clean_env_val("UEC_GOOGLE_SHEET_ID", "GOOGLE_SHEET_ID")
        self.google_sheet_webhook_url: str = _clean_env_val("UEC_GOOGLE_SHEET_WEBHOOK_URL", "GOOGLE_SHEET_WEBHOOK_URL")

        self.smtp_host: str = _clean_env_val("UEC_SMTP_HOST", "SMTP_HOST") or "smtp.gmail.com"
        smtp_port_raw = _clean_env_val("UEC_SMTP_PORT", "SMTP_PORT") or "587"
        try:
            self.smtp_port: int = int(smtp_port_raw)
        except ValueError:
            self.smtp_port = 587
        self.smtp_user: str = _clean_env_val("UEC_SMTP_USER", "SMTP_USER")
        self.smtp_password: str = _clean_env_val("UEC_SMTP_PASSWORD", "SMTP_PASSWORD")
        self.smtp_from: str = _clean_env_val("UEC_SMTP_FROM", "SMTP_FROM") or self.smtp_user
        smtp_ssl_raw = _clean_env_val("UEC_SMTP_USE_SSL", "SMTP_USE_SSL").lower()
        self.smtp_use_ssl: bool = smtp_ssl_raw in ("1", "true", "yes") or self.smtp_port == 465
        self.mail_webhook_url: str = _clean_env_val("UEC_MAIL_WEBHOOK_URL", "MAIL_WEBHOOK_URL")
        self.mail_webhook_secret: str = _clean_env_val("UEC_MAIL_WEBHOOK_SECRET", "MAIL_WEBHOOK_SECRET")

    @property
    def firebase_config(self) -> Dict[str, str]:
        return {
            "apiKey": self.firebase_api_key,
            "authDomain": self.firebase_auth_domain,
            "projectId": self.firebase_project_id,
            "storageBucket": self.firebase_storage_bucket,
            "messagingSenderId": self.firebase_messaging_sender_id,
            "appId": self.firebase_app_id,
        }

    @property
    def firebase_enabled(self) -> bool:
        return bool(self.firebase_api_key and self.firebase_auth_domain and self.firebase_project_id)

    @property
    def razorpay_enabled(self) -> bool:
        return bool(self.razorpay_key_id and self.razorpay_key_secret)

    @property
    def whatsapp_meta_enabled(self) -> bool:
        return bool(self.whatsapp_access_token and self.whatsapp_phone_number_id)

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.whatsapp_meta_enabled or self.whatsapp_webhook_url)

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    @property
    def mail_webhook_enabled(self) -> bool:
        return bool(self.mail_webhook_url)

    @property
    def mail_enabled(self) -> bool:
        return bool(self.mail_webhook_enabled or self.smtp_enabled)


settings = Settings()
