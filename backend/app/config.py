from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _ssl_connect_arg():
    """Build an SSL context asyncpg/Neon can use (plain True often hangs)."""
    import ssl

    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = ssl.create_default_context()
        return ctx


def async_database_url(url: str) -> tuple[str, dict]:
    """Normalize Neon/Postgres URLs for SQLAlchemy asyncpg.

    Returns (sqlalchemy_url, connect_args). Neon often ships `ssl=require`;
    asyncpg rejects that query param — we strip it and pass an SSL context.
    """
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    elif not url.startswith("postgresql+asyncpg://"):
        return url, {}

    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    connect_args: dict = {}

    ssl_val = query.pop("ssl", None)
    sslmode = query.pop("sslmode", None)
    # Neon's default connection string has this libpq-only option; asyncpg rejects it.
    query.pop("channel_binding", None)
    wants_ssl = False
    if ssl_val is not None and str(ssl_val).lower() not in {"0", "false", "disable", "off"}:
        wants_ssl = True
    if sslmode and str(sslmode).lower() not in {"disable", "allow", "prefer"}:
        wants_ssl = True
    if "neon.tech" in (parsed.hostname or ""):
        wants_ssl = True

    if wants_ssl:
        connect_args["ssl"] = _ssl_connect_arg()
        connect_args["timeout"] = 30

    clean = parsed._replace(query=urlencode(query))
    return urlunparse(clean), connect_args


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    xai_api_key: str = ""
    grok_model: str = "grok-4.3"  # cheapest xAI text model with tool calling
    # When true, skip xAI and apply a deterministic local edit (for smoke without credits).
    pass_agent_stub: bool = False
    database_url: str = "postgresql+asyncpg://localhost/pass"
    frontend_origin: str = "http://localhost:3000"

    # Sign-in with the GitHub App (app/auth.py).
    github_app_client_id: str = ""
    github_app_client_secret: str = ""
    # The app's name in github.com/apps/<slug>: where people install it on their repositories.
    github_app_slug: str = ""
    # Fernet key that encrypts the GitHub tokens stored in the database.
    token_encryption_key: str = ""
    # Who may use Pass: GitHub logins, comma-separated. Empty lets nobody in.
    allowed_github_logins: str = ""
    # Address of the site in the browser. It proxies /api/* to this API.
    app_url: str = "http://localhost:3000"

    @property
    def frontend_origins(self) -> list[str]:
        """FRONTEND_ORIGIN may list several origins, comma-separated.

        An origin is scheme + host only: a pasted page URL such as
        https://passvienna.vercel.app/workspace/ is cut to https://passvienna.vercel.app.
        """
        origins: list[str] = []
        for raw in self.frontend_origin.split(","):
            parsed = urlparse(raw.strip())
            if parsed.scheme and parsed.netloc:
                origin = f"{parsed.scheme}://{parsed.netloc}"
                if origin not in origins:
                    origins.append(origin)
        return origins

    @property
    def allowed_logins(self) -> set[str]:
        """ALLOWED_GITHUB_LOGINS in lower case: GitHub logins do not depend on case."""
        logins = (raw.strip().lower() for raw in self.allowed_github_logins.split(","))
        return {login for login in logins if login}

    @property
    def public_url(self) -> str:
        """APP_URL without a trailing slash."""
        return self.app_url.strip().rstrip("/")

    @property
    def github_callback_url(self) -> str:
        return f"{self.public_url}/api/auth/github/callback"

    @property
    def github_install_url(self) -> str | None:
        slug = self.github_app_slug.strip()
        return f"https://github.com/apps/{quote(slug, safe='')}/installations/new" if slug else None

    @property
    def secure_cookies(self) -> bool:
        """Browsers drop Secure cookies on plain http, so local runs go without."""
        return urlparse(self.public_url).scheme == "https"

    @property
    def trusted_origins(self) -> set[str]:
        """Sites allowed to send POST requests."""
        app = urlparse(self.public_url)
        return {f"{app.scheme}://{app.netloc}", *self.frontend_origins}

    @property
    def sqlalchemy_url(self) -> str:
        url, _ = async_database_url(self.database_url)
        return url

    @property
    def sqlalchemy_connect_args(self) -> dict:
        _, args = async_database_url(self.database_url)
        return args


@lru_cache
def get_settings() -> Settings:
    return Settings()
