"""Application settings, read from environment variables (set them in Render's dashboard or a local .env)."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Minimal .env loader for local development (Render injects real environment variables)."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.environ.get("APP_NAME", "EDLIZ Clinical Guide")
    # Secret used to sign login cookies. Must be a long random string in production.
    secret_key: str = os.environ.get("SECRET_KEY", "dev-only-change-me")
    # Login is required unless PUBLIC_ACCESS=true (only after MoHCC permission to publish).
    public_access: bool = _bool("PUBLIC_ACCESS", False)
    # Users: JSON object {"username": "scrypt$...hash"} produced by scripts/manage_users.py
    users: dict = field(default_factory=lambda: json.loads(os.environ.get("APP_USERS", "{}") or "{}"))
    # AI provider: "gemini" (free tier) or "claude"
    ai_provider: str = os.environ.get("AI_PROVIDER", "gemini").strip().lower()
    gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "")
    gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash,gemini-3.5-flash,gemini-3.5-flash-lite")
    anthropic_api_key: str = os.environ.get("ANTHROPIC_API_KEY", "")
    claude_model: str = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
    # Questions per user per hour sent to the AI (protects the free quota / budget)
    ai_hourly_limit: int = int(os.environ.get("AI_HOURLY_LIMIT", "30"))
    db_path: Path = Path(os.environ.get("EDLIZ_DB", str(BASE_DIR / "data" / "edliz.db")))
    # Secure cookies need HTTPS; Render serves HTTPS, local development uses http.
    secure_cookies: bool = _bool("SECURE_COOKIES", False)


settings = Settings()
