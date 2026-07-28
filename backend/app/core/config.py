"""Settings.

Deliberately small. Anything that is a policy decision rather than a secret
lives in code or in per-sprint settings you edit from the admin UI - an env
file with forty knobs is forty things to get wrong.

Everything here is either a credential, an address, or the one flag that
decides whether Relay writes to Jira.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Where Relay is reachable -----------------------------------------
    # Everything else (frontend URL, OAuth callback, CORS) is derived from
    # this, so there is exactly one address to change when you deploy.
    PUBLIC_URL: str = "http://localhost:8080"

    # --- Datastore --------------------------------------------------------
    MONGO_URL: str = "mongodb://mongo:27017"
    MONGO_DB: str = "relay"

    # --- Secrets ----------------------------------------------------------
    SECRET_KEY: str = ""

    ATLASSIAN_CLIENT_ID: str = ""
    ATLASSIAN_CLIENT_SECRET: str = ""

    BITBUCKET_WORKSPACE: str = ""

    # Bitbucket OAuth consumer, registered once on the workspace. Each member
    # then authorises individually, so Relay reads pull requests as them
    # rather than through one person's shared credential.
    #   Workspace settings -> OAuth consumers -> Add consumer
    #   Callback URL: <PUBLIC_URL>/api/v1/auth/bitbucket/callback
    #   Permissions: Repositories Read, Pull requests Read
    BITBUCKET_CLIENT_ID: str = ""
    BITBUCKET_CLIENT_SECRET: str = ""

    TEAMS_WEBHOOK_URL: str = ""

    # --- The one behavioural switch ---------------------------------------
    # Off by default so you can point Relay at a real board and watch it work
    # before it is allowed to change anything in Jira.
    JIRA_WRITEBACK: bool = False

    # --- Derived ----------------------------------------------------------
    APP_NAME: str = "Relay"
    API_PREFIX: str = "/api/v1"

    @property
    def redirect_uri(self) -> str:
        return f"{self.PUBLIC_URL}{self.API_PREFIX}/auth/callback"

    @property
    def cors_origins(self) -> list[str]:
        # The SPA is served same-origin behind nginx, so this only matters for
        # a separate Vite dev server.
        return list({self.PUBLIC_URL, "http://localhost:5173", "http://localhost:8080"})

    @property
    def secure_cookies(self) -> bool:
        return self.PUBLIC_URL.startswith("https://")

    @property
    def atlassian_scopes(self) -> str:
        """Scopes Relay asks Atlassian for - granular only, never mixed.

        Atlassian evaluates a token against one scope family. Asking for
        classic (`read:jira-work`) alongside granular
        (`read:board-scope:jira-software`) makes board and sprint calls fail
        with "Unauthorized; scope does not match" even though both appear on
        the token. So this list is granular throughout.

        Grouped by what Relay actually calls:
          boards and sprints  -> /rest/agile/1.0/*
          issues and subtasks -> /rest/api/3/issue/*
          write-back          -> assignee and comment on a sub-task
        """
        return " ".join(
            [
                # Identity and refresh
                "read:me",
                "offline_access",
                # Jira Software - boards and sprints.
                # Listing a sprint's issues also needs read:jql:jira, because
                # that endpoint accepts a jql parameter even when unused.
                "read:board-scope:jira-software",
                "read:sprint:jira-software",
                "read:issue-details:jira",
                "read:jql:jira",
                "read:epic:jira-software",
                # Jira platform - issues, sub-tasks, projects, users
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
                # Write-back: reassign a sub-task and explain why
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

# Policy defaults. These are starting values for a new sprint; each sprint
# owns its own copy and admins change them in the UI, not here.
DEFAULT_SLA_HOURS = 24
DEFAULT_MAX_HOPS = 2
DEFAULT_MAX_CONCURRENT = 3
DEFAULT_WORKING_DAYS = [0, 1, 2, 3, 4]
SLA_TICK_SECONDS = 60
JIRA_POLL_SECONDS = 120
ACCESS_TTL_MINUTES = 60
REFRESH_TTL_DAYS = 30