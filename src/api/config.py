"""API-specific configuration settings."""

import re
import secrets
import warnings

from django.core.exceptions import ImproperlyConfigured
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.habit_reward_project.secret_key import secret_key_problem

# Generate a fallback key for development only
_DEV_SECRET_KEY = secrets.token_urlsafe(32)

# Browsers send origins in exactly this form and Starlette compares strings, so
# any other spelling would never match.
_CORS_ORIGIN = re.compile(r"https://[a-z0-9.-]+(:[0-9]+)?")


class APISettings(BaseSettings):
    """API configuration loaded from environment variables."""

    # JWT signing key. Required outside DEBUG, see check_startup().
    api_secret_key: str = ""
    api_access_token_expire_minutes: int = 15
    api_refresh_token_expire_days: int = 7
    api_algorithm: str = "HS256"

    # Browser origins allowed to call the API from another site, comma-separated.
    # Empty: none. The web app shares the API's origin and needs no entry.
    api_cors_origins: str = ""

    # Rate Limiting (requests per minute)
    api_rate_limit: int = 100

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    def check_startup(self, debug: bool) -> None:
        """Refuse an unsafe configuration, as settings.py does for SECRET_KEY.

        Called when the app is created, not on import: collectstatic, other
        management commands and the bot process do not need the API key.

        Args:
            debug: Django's DEBUG. When True, a bad key only causes a warning
                and CORS origins are not checked.

        Raises:
            ImproperlyConfigured: If the key or a CORS origin is not acceptable.
        """
        problem = secret_key_problem(self.api_secret_key, "API_SECRET_KEY")
        if problem:
            hint = "Generate one with: openssl rand -hex 32"
            if not debug:
                raise ImproperlyConfigured(f"{problem}. {hint}")
            if not self.api_secret_key.strip():
                problem += "; using a random key, so tokens stop working on restart"
            warnings.warn(
                f"{problem}; allowed only because DEBUG=True. {hint}",
                RuntimeWarning,
                stacklevel=2,
            )
        if debug:
            return
        for origin in self.cors_origins_list:
            if not _CORS_ORIGIN.fullmatch(origin) or origin.endswith(":443"):
                raise ImproperlyConfigured(
                    f"API_CORS_ORIGINS has an invalid origin {origin!r}. Use the exact "
                    "form https://host[:port]: lowercase, no path, no trailing slash, "
                    "no :443, no wildcard"
                )

    def get_secret_key(self) -> str:
        """Return the JWT signing key, or the per-process development key."""
        return self.api_secret_key.strip() or _DEV_SECRET_KEY

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse CORS origins from the comma-separated string."""
        return [item.strip() for item in self.api_cors_origins.split(",") if item.strip()]


# Global API settings instance
api_settings = APISettings()
