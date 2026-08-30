from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    PUBLIC_URL: str = "http://localhost:8080"

    # --- Datastore --------------------------------------------------------
    MONGO_URL: str = "mongodb://mongo:27017"
    MONGO_DB: str = "relay"

    # --- Secrets ----------------------------------------------------------
    SECRET_KEY: str = ""

    ATLASSIAN_CLIENT_ID: str = ""
    ATLASSIAN_CLIENT_SECRET: str = ""

    BITBUCKET_WORKSPACE: str = ""

    BITBUCKET_CLIENT_ID: str = ""
    BITBUCKET_CLIENT_SECRET: str = ""

    TEAMS_WEBHOOK_URL: str = ""

    JIRA_WRITEBACK: bool = False

    APP_NAME: str = "Relay"
    API_PREFIX: str = "/api/v1"

    @property
    def redirect_uri(self) -> str:
        return f"{self.PUBLIC_URL}{self.API_PREFIX}/auth/callback"

    @property
    def cors_origins(self) -> list[str]:
        return list({self.PUBLIC_URL, "http://localhost:5173", "http://localhost:8080"})

    @property
    def secure_cookies(self) -> bool:
        return self.PUBLIC_URL.startswith("https://")

    @property
    def atlassian_scopes(self) -> str:
        return " ".join(
            [
                "read:me",
                "offline_access",
                "read:board-scope:jira-software",
                "read:sprint:jira-software",
                "read:issue-details:jira",
                "read:jql:jira",
                "read:epic:jira-software",
                "read:issue:jira",
                "read:issue-meta:jira",
                "read:issue-status:jira",
                "read:project:jira",
                "read:user:jira",
                "read:avatar:jira",
                "read:field:jira",
                "read:issue-type:jira",
                "read:status:jira",
                "read:application-role:jira",
                "read:group:jira",
                "write:issue:jira",
                "write:comment:jira",
                "read:comment:jira",
            ]
        )

    @property
    def teams_enabled(self) -> bool:
        return bool(self.TEAMS_WEBHOOK_URL)

    @property
    def bitbucket_configured(self) -> bool:
        """Whether members are *able* to connect. Each still authorises."""
        return bool(
            self.BITBUCKET_WORKSPACE
            and self.BITBUCKET_CLIENT_ID
            and self.BITBUCKET_CLIENT_SECRET
        )

    @property
    def bitbucket_redirect_uri(self) -> str:
        return f"{self.PUBLIC_URL}{self.API_PREFIX}/auth/bitbucket/callback"

    def check(self) -> None:
        """Fail at boot rather than at first login."""
        missing = [
            name
            for name in ("SECRET_KEY", "ATLASSIAN_CLIENT_ID", "ATLASSIAN_CLIENT_SECRET")
            if not getattr(self, name)
        ]
        if missing:
            raise RuntimeError(
                "Missing required settings: "
                + ", ".join(missing)
                + "\nGenerate a key with:  openssl rand -hex 32"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


DEFAULT_SLA_HOURS = 24
DEFAULT_MAX_HOPS = 2
DEFAULT_MAX_CONCURRENT = 3
DEFAULT_WORKING_DAYS = [0, 1, 2, 3, 4]
SLA_TICK_SECONDS = 60

JIRA_POLL_SECONDS = 600
ACCESS_TTL_MINUTES = 60
REFRESH_TTL_DAYS = 30