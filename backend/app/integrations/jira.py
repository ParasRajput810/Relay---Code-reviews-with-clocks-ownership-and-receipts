"""Jira REST access.

Two APIs are in play. The platform API (`/rest/api/3`) handles issues,
comments and assignees. The Agile API (`/rest/agile/1.0`) handles boards and
sprints, which is where the sprint roster and story list come from.

Reads are always live, even when `DRY_RUN_INTEGRATIONS` is on - you cannot
test an import against fake data. Only *writes* respect the dry-run flag, so
you can pull a real board without Relay touching it.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from app.core.config import settings
from app.core.ratelimit import JIRA as JIRA_BUDGET
from app.core.security import decrypt, encrypt
from app.integrations import atlassian
from app.models.entities import User

log = logging.getLogger(__name__)


class JiraError(RuntimeError):
    """Raised with a message meant to be shown to the person, not logged."""


class JiraClient:
    def __init__(self, access_token: str, cloud_id: str) -> None:
        self._token = access_token
        self._cloud = cloud_id
        self._base = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3"
        self._agile = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/agile/1.0"

    @property
    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def _call(self, method: str, url: str, **kw):
        await JIRA_BUDGET.take()
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.request(method, url, headers=self._headers, **kw)
        if resp.status_code in (401, 403):
            # Carry Atlassian's own words through. Guessing at the cause from
            # the status code alone sends people down the wrong path.
            body = resp.text[:300].strip() or "(empty response body)"
            raise JiraError(f"Jira returned {resp.status_code} for {url}\n{body}")
        if resp.status_code >= 400:
            raise JiraError(f"Jira returned {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else {}

    # --- Reads (always live) ----------------------------------------------
    async def _get(self, url: str, params: dict | None = None):
        return await self._call("GET", url, params=params)

    async def boards(self) -> list[dict]:
        """Every board, following pagination.

        Teams accumulate boards - one per project, plus every experiment
        anyone ever made. Fetching a single page silently hides whichever
        board someone actually wants.
        """
        out: list[dict] = []
        start = 0
        while True:
            data = await self._get(
                f"{self._agile}/board", {"startAt": start, "maxResults": 50}
            )
            values = data.get("values", []) or []
            out.extend(values)
            if data.get("isLast", True) or not values or len(out) >= 2000:
                break
            start += len(values)
        return out

    async def sprints(self, board_id: str, state: str = "active,future") -> list[dict]:
        """All sprints on a board, following pagination."""
        out: list[dict] = []
        start = 0
        while True:
            data = await self._get(
                f"{self._agile}/board/{board_id}/sprint",
                {"state": state, "startAt": start, "maxResults": 50},
            )
            values = data.get("values", []) or []
            out.extend(values)
            if data.get("isLast", True) or not values or len(out) >= 500:
                break
            start += len(values)
        return out

    async def sprint_issues(
        self, sprint_id: str, board_id: str | None = None
    ) -> list[dict]:
        """Every issue on a sprint, following pagination.

        Two routes reach the same data and they need different scopes:

          /board/{boardId}/sprint/{sprintId}/issue  -> board scopes
          /sprint/{sprintId}/issue                  -> also needs read:jql:jira

        The board-scoped route is tried first because it reuses the scope
        that listing boards already proved works. The direct route is the
        fallback for callers that have no board id to hand.
        """
        paths = []
        if board_id:
            paths.append(f"{self._agile}/board/{board_id}/sprint/{sprint_id}/issue")
        paths.append(f"{self._agile}/sprint/{sprint_id}/issue")

        failures: list[str] = []
        for path in paths:
            try:
                return await self._collect_issues(path)
            except JiraError as exc:
                failures.append(f"{path.split('/rest/')[-1]} -> {exc}")
                continue
        raise JiraError(
            "Could not read sprint issues. Routes tried:\n" + "\n".join(failures)
        )

    async def _collect_issues(self, path: str) -> list[dict]:
        issues: list[dict] = []
        start = 0
        while True:
            data = await self._get(
                path,
                {
                    "startAt": start,
                    "maxResults": 50,
                    "fields": "summary,status,issuetype,assignee,creator,reporter,parent,subtasks",
                },
            )
            batch = data.get("issues", []) or []
            issues.extend(batch)
            start += len(batch)
            if not batch or start >= data.get("total", 0):
                break
        return issues

    async def search_users(self, query: str = "", limit: int = 50) -> list[dict]:
        """Search the Jira user directory.

        Several endpoints return users and which ones a token may call
        depends on its scope family, so each is tried in turn and the first
        that answers wins. Guessing one and giving up would leave people
        unable to find colleagues who happen not to have touched the current
        sprint.

        An empty query lists everyone the directory will hand over.
        """
        attempts = [
            # Broadest: every user on the site.
            (f"{self._base}/users/search", {"query": query, "maxResults": limit}),
            # Directory search, same shape, different permission checks.
            (f"{self._base}/user/search", {"query": query or ".", "maxResults": limit}),
            # Assignable users, which most tokens can reach even when the
            # directory endpoints are closed.
            (
                f"{self._base}/user/assignable/multiProjectSearch",
                {"projectKeys": "", "query": query, "maxResults": limit},
            ),
        ]

        for url, params in attempts:
            try:
                data = await self._get(url, {k: v for k, v in params.items() if v != ""})
            except JiraError:
                continue
            if isinstance(data, list) and data:
                return data
        return []

    async def project_users(self, project_key: str, query: str = "", limit: int = 50) -> list[dict]:
        """Users who can be assigned work on one project.

        Usually reachable when the site-wide directory is not, and scoped to
        people who actually work on this team's project rather than everyone
        in the organisation.
        """
        try:
            data = await self._get(
                f"{self._base}/user/assignable/search",
                {"project": project_key, "query": query, "maxResults": limit},
            )
            return data if isinstance(data, list) else []
        except JiraError:
            return []

    async def site_url(self) -> str | None:
        """The team's own Jira hostname, e.g. https://acme.atlassian.net.

        Issue links are built from this. Guessing at a hostname produces
        links that 404, which is worse than showing none.
        """
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(
                    "https://api.atlassian.com/oauth/token/accessible-resources",
                    headers=self._headers,
                )
            if resp.status_code >= 400:
                return None
            for site in resp.json():
                if site.get("id") == self._cloud:
                    return site.get("url")
        except Exception:  # noqa: BLE001
            return None
        return None

    async def issue(self, key: str) -> dict:
        """Fetch one issue.

        The Agile route is tried first. It returns the same fields but is
        covered by `read:issue-details:jira`, whereas the platform route
        needs platform scopes that granular-scoped tokens do not always
        carry - which shows up as a 401 on an otherwise healthy connection.
        """
        params = {
            "fields": "summary,status,issuetype,assignee,creator,reporter,parent,subtasks"
        }
        try:
            return await self._get(f"{self._agile}/issue/{key}", params)
        except JiraError:
            return await self._get(f"{self._base}/issue/{key}", params)

    # --- Writes (respect dry run) -----------------------------------------
    async def _write(self, method: str, path: str, **kw):
        if not settings.JIRA_WRITEBACK:
            log.info("[jira dry-run] %s %s %s", method, path, kw.get("json"))
            return {"dryRun": True}
        return await self._call(method, f"{self._base}{path}", **kw)

    async def assign_issue(self, issue_key: str, account_id: str | None):
        return await self._write(
            "PUT", f"/issue/{issue_key}/assignee", json={"accountId": account_id}
        )

    async def add_comment(self, issue_key: str, text: str):
        body = {
            "body": {
                "type": "doc",
                "version": 1,
                "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": text}]}
                ],
            }
        }
        return await self._write("POST", f"/issue/{issue_key}/comment", json=body)

    async def set_fields(self, issue_key: str, fields: dict):
        return await self._write("PUT", f"/issue/{issue_key}", json={"fields": fields})


# --------------------------------------------------------------------------
# Token handling
# --------------------------------------------------------------------------
async def accessible_resources(user: User) -> list[dict]:
    """Which Atlassian sites this member's token can actually reach.

    An empty list is the tell-tale for a token that authenticates fine but has
    no site attached - which looks identical to a scope problem from the
    outside.
    """
    tokens = user.tokens
    if tokens is None or not tokens.access:
        return []
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            "https://api.atlassian.com/oauth/token/accessible-resources",
            headers={"Authorization": f"Bearer {decrypt(tokens.access)}"},
        )
    if resp.status_code >= 400:
        return [{"error": f"{resp.status_code}: {resp.text[:200]}"}]
    return [
        {"id": r.get("id"), "name": r.get("name"), "url": r.get("url"),
         "scopes": r.get("scopes", [])}
        for r in resp.json()
    ]


async def client_for_user(user: User) -> JiraClient:
    """Build a client from the signed-in person's own Atlassian token.

    Relay has no service account - it acts as the user, so Jira's audit trail
    attributes a reassignment to whoever triggered it rather than to a robot
    nobody can trace.
    """
    tokens = user.tokens
    if tokens is None or not tokens.access:
        raise JiraError("No Atlassian session stored. Sign out and sign in again.")

    access = decrypt(tokens.access)
    expires_at = tokens.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)

    if expires_at is not None and expires_at <= datetime.now(UTC):
        refresh_token = decrypt(tokens.refresh)
        if not refresh_token:
            raise JiraError("Your Atlassian session expired. Sign in again.")
        payload = await atlassian.refresh(refresh_token)
        access = payload["access_token"]
        tokens.access = encrypt(access)
        if payload.get("refresh_token"):
            tokens.refresh = encrypt(payload["refresh_token"])
        tokens.expires_at = atlassian.expiry_from(payload)
        await user.save()

    cloud_id = tokens.cloud_id
    if not cloud_id:
        cloud_id = await atlassian.fetch_cloud_id(access)
        tokens.cloud_id = cloud_id
        await user.save()

    if not cloud_id:
        raise JiraError(
            "Could not work out which Jira site to use. Re-authorise and pick "
            "your site during consent."
        )

    return JiraClient(access, cloud_id)