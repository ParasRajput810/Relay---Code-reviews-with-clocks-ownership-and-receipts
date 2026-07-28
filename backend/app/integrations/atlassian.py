"""Atlassian OAuth 2.0 (3LO). The only way into Relay."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx

from app.core.config import settings

AUTH_URL = "https://auth.atlassian.com/authorize"
TOKEN_URL = "https://auth.atlassian.com/oauth/token"
RESOURCE_URL = "https://api.atlassian.com/oauth/token/accessible-resources"
ME_URL = "https://api.atlassian.com/me"


def build_authorize_url(
    state: str | None = None, force_consent: bool = False
) -> tuple[str, str]:
    """Consent is requested once, not on every sign-in.

    `prompt=consent` re-shows the approval screen every time, which is noise
    for returning users. Omitting it lets Atlassian reuse the existing grant.

    But a reused grant carries the scopes it was originally approved with. If
    the app gained Jira permissions after someone first authorised it, their
    token will sign them in and then be rejected by the Jira API. That is what
    `force_consent` is for: it makes Atlassian issue a fresh grant covering
    the current scope list.
    """
    state = state or secrets.token_urlsafe(24)
    params = {
        "audience": "api.atlassian.com",
        "client_id": settings.ATLASSIAN_CLIENT_ID,
        "scope": settings.atlassian_scopes,
        "redirect_uri": settings.redirect_uri,
        "state": state,
        "response_type": "code",
    }
    if force_consent:
        params["prompt"] = "consent"
    return f"{AUTH_URL}?{urlencode(params)}", state


async def exchange_code(code: str) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            TOKEN_URL,
            json={
                "grant_type": "authorization_code",
                "client_id": settings.ATLASSIAN_CLIENT_ID,
                "client_secret": settings.ATLASSIAN_CLIENT_SECRET,
                "code": code,
                "redirect_uri": settings.redirect_uri,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def refresh(refresh_token: str) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            TOKEN_URL,
            json={
                "grant_type": "refresh_token",
                "client_id": settings.ATLASSIAN_CLIENT_ID,
                "client_secret": settings.ATLASSIAN_CLIENT_SECRET,
                "refresh_token": refresh_token,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def fetch_profile(access_token: str) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"})
        resp.raise_for_status()
        return resp.json()


async def fetch_cloud_id(access_token: str) -> str | None:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            RESOURCE_URL, headers={"Authorization": f"Bearer {access_token}"}
        )
        resp.raise_for_status()
        data = resp.json()
        return data[0]["id"] if data else None


def expiry_from(payload: dict) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=int(payload.get("expires_in", 3600)))