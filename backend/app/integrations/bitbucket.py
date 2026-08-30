"""Bitbucket Cloud access, authorised per member.

Each person connects their own Bitbucket account, exactly as they do with
Jira. Relay then reads pull requests as them, so nobody's access depends on
one colleague's credential still existing - and a member who leaves takes
only their own connection with them.

The workspace registers a single OAuth consumer; the client id and secret
identify *Relay*, not a user. Every member still authorises individually.

Read-only throughout. Relay never writes to Bitbucket.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.ratelimit import BITBUCKET as BB_BUDGET
from app.core.security import decrypt, encrypt
from app.models.entities import BitbucketTokens, User

log = logging.getLogger(__name__)

API = "https://api.bitbucket.org/2.0"
AUTHORIZE_URL = "https://bitbucket.org/site/oauth2/authorize"
TOKEN_URL = "https://bitbucket.org/site/oauth2/access_token"

JIRA_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")


class BitbucketError(RuntimeError):
    """Message intended for the person, not the log."""


class BitbucketNotConnected(BitbucketError):
    """This member has not authorised Bitbucket yet."""


# --------------------------------------------------------------------------
# OAuth
# --------------------------------------------------------------------------
def build_authorize_url(state: str | None = None) -> tuple[str, str]:
    """Bitbucket defines scopes on the consumer, not per request, so there is
    no scope parameter here."""
    state = state or secrets.token_urlsafe(24)
    params = {
        "client_id": settings.BITBUCKET_CLIENT_ID,
        "response_type": "code",
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}", state


async def _token_request(data: dict) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            TOKEN_URL,
            auth=(settings.BITBUCKET_CLIENT_ID, settings.BITBUCKET_CLIENT_SECRET),
            data=data,
        )
    if resp.status_code == 401:
        raise BitbucketError(
            "Bitbucket rejected the consumer key or secret. Check "
            "BITBUCKET_CLIENT_ID and BITBUCKET_CLIENT_SECRET."
        )
    if resp.status_code >= 400:
        raise BitbucketError(f"Bitbucket token request failed: {resp.text[:200]}")
    return resp.json()


async def exchange_code(code: str) -> dict:
    return await _token_request({"grant_type": "authorization_code", "code": code})


async def refresh_token(token: str) -> dict:
    return await _token_request({"grant_type": "refresh_token", "refresh_token": token})


def expiry_from(payload: dict) -> datetime:
    # Bitbucket tokens last two hours; renew a minute early to avoid a token
    # expiring mid-request.
    return datetime.now(UTC) + timedelta(seconds=int(payload.get("expires_in", 7200)) - 60)


async def fetch_profile(access_token: str) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            f"{API}/user", headers={"Authorization": f"Bearer {access_token}"}
        )
    if resp.status_code >= 400:
        return {}
    return resp.json()


async def store_tokens(user: User, payload: dict) -> None:
    profile = await fetch_profile(payload["access_token"])
    user.bitbucket = BitbucketTokens(
        access=encrypt(payload["access_token"]),
        refresh=encrypt(payload.get("refresh_token", "")),
        expires_at=expiry_from(payload),
        account_id=profile.get("account_id") or profile.get("uuid"),
        username=profile.get("username") or profile.get("nickname"),
    )
    if user.bitbucket.account_id:
        user.bitbucket_uuid = user.bitbucket.account_id
    await user.save()


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------
def extract_jira_key(*candidates: str | None) -> str | None:
    """Find the story key in a branch name, PR title or description."""
    for text in candidates:
        if not text:
            continue
        match = JIRA_KEY_RE.search(text)
        if match:
            return match.group(1)
    return None


# --------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------
class BitbucketClient:
    """Reads Bitbucket as one specific member.

    Build it with `for_user`, which handles decryption and token refresh.
    """

    def __init__(self, user: User, workspace: str | None = None) -> None:
        self._user = user
        self._workspace = workspace or settings.BITBUCKET_WORKSPACE

    @property
    def workspace(self) -> str:
        return self._workspace

    async def _bearer(self) -> str:
        tokens = self._user.bitbucket
        if tokens is None or not tokens.access:
            raise BitbucketNotConnected(
                f"{self._user.display_name} has not connected Bitbucket yet."
            )

        expires_at = tokens.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)

        if expires_at is not None and expires_at <= datetime.now(UTC):
            refresh = decrypt(tokens.refresh)
            if not refresh:
                raise BitbucketNotConnected(
                    "Your Bitbucket session expired. Reconnect Bitbucket."
                )
            payload = await refresh_token(refresh)
            tokens.access = encrypt(payload["access_token"])
            if payload.get("refresh_token"):
                tokens.refresh = encrypt(payload["refresh_token"])
            tokens.expires_at = expiry_from(payload)
            await self._user.save()

        return decrypt(tokens.access)

    async def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {await self._bearer()}",
            "Accept": "application/json",
        }

    async def _get(self, path: str, params: dict | None = None) -> dict:
        if not self._workspace:
            raise BitbucketError("BITBUCKET_WORKSPACE is not set.")
        await BB_BUDGET.take()
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{API}{path}", headers=await self._headers(), params=params
            )
        if resp.status_code == 401:
            raise BitbucketNotConnected(
                "Bitbucket rejected the session. Reconnect Bitbucket."
            )
        if resp.status_code == 403:
            # Which permission is missing depends on what was being read, so
            # name the endpoint rather than give one blanket answer that sends
            # people to the wrong checkbox.
            if "/members" in path:
                needed = "Account: Read"
            elif "/pullrequests" in path:
                needed = "Pull requests: Read"
            else:
                needed = "Repositories: Read"
            raise BitbucketError(
                f"Your Bitbucket connection is missing the {needed} permission. "
                "Add it to the OAuth consumer in Workspace settings, then "
                "reconnect Bitbucket."
            )
        if resp.status_code == 429:
            raise BitbucketError(
                "Bitbucket is rate limiting this connection. Wait a minute, "
                "then try again."
            )
        if resp.status_code >= 400:
            raise BitbucketError(f"Bitbucket returned {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else {}

    async def _paged(self, path: str, params: dict | None = None, limit: int = 200) -> list[dict]:
        out: list[dict] = []
        page = await self._get(path, params)
        while True:
            out.extend(page.get("values", []) or [])
            nxt = page.get("next")
            if not nxt or len(out) >= limit:
                break
            await BB_BUDGET.take()
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(nxt, headers=await self._headers())
            if resp.status_code >= 400:
                break
            page = resp.json()
        return out[:limit]

    # --- Reads ------------------------------------------------------------
    async def check(self) -> dict:
        """Cheapest possible liveness probe.

        The status card polls this on every page load, so it must not
        paginate. Asking for a single repository confirms the token works and
        the workspace exists without walking hundreds of pages - which is what
        was tripping Bitbucket's rate limiter.
        """
        data = await self._get(
            f"/repositories/{self._workspace}", {"pagelen": 1, "fields": "size"}
        )
        return {"ok": True, "repositories": data.get("size")}

    async def workspace_members(self) -> list[dict]:
        """Everyone in the Bitbucket workspace.

        Lets an admin add the team in one go instead of waiting for each
        person to sign in before they can be rostered.

        Needs the consumer's **Account: Read** permission - a different one
        from the repository and pull-request scopes the rest of Relay uses,
        so this can fail on its own while everything else works.
        """
        try:
            members = await self._paged(
                f"/workspaces/{self._workspace}/members", {"pagelen": 100}, limit=500
            )
        except BitbucketError as exc:
            if "403" in str(exc) or "permission" in str(exc).lower():
                raise BitbucketError(
                    "Listing workspace members needs the Account: Read permission "
                    "on the OAuth consumer. Add it in Workspace settings -> OAuth "
                    "consumers, then reconnect Bitbucket. Everything else in Relay "
                    "works without it."
                ) from exc
            raise
        out = []
        for entry in members:
            person = entry.get("user") or entry
            out.append(
                {
                    "account_id": person.get("account_id") or person.get("uuid"),
                    "display_name": person.get("display_name")
                    or person.get("nickname")
                    or "Unknown",
                    "nickname": person.get("nickname"),
                    "avatar_url": ((person.get("links") or {}).get("avatar") or {}).get("href"),
                }
            )
        return [m for m in out if m["account_id"]]

    async def people_from_activity(self, repo_limit: int = 6) -> list[dict]:
        """Derive the team from pull request data.

        Listing workspace members needs Account: Read, which requires being a
        workspace admin - not everyone running Relay is one. But PR authors
        and reviewers are visible with the pull-request permission we already
        have, and in practice that *is* the team: anyone who has opened or
        reviewed a PR is exactly who Relay cares about.

        Scans the most recently updated repositories only, since walking an
        entire workspace trips Bitbucket's rate limiter.
        """
        found: dict[str, dict] = {}

        def remember(person: dict | None) -> None:
            if not person:
                return
            account = person.get("account_id") or person.get("uuid")
            if not account:
                return
            entry = found.setdefault(
                account,
                {
                    "account_id": account,
                    "display_name": person.get("display_name")
                    or person.get("nickname")
                    or "Unknown",
                    "nickname": person.get("nickname"),
                    "avatar_url": ((person.get("links") or {}).get("avatar") or {}).get(
                        "href"
                    ),
                    "seen": 0,
                },
            )
            entry["seen"] += 1

        repos = await self.repositories()
        for repo in repos[:repo_limit]:
            slug = repo.get("slug")
            if not slug:
                continue
            try:
                prs = await self._paged(
                    f"/repositories/{self._workspace}/{slug}/pullrequests",
                    {"state": ["OPEN", "MERGED"], "pagelen": 50},
                    limit=50,
                )
            except BitbucketError:
                continue

            for pr in prs:
                remember(pr.get("author"))
                for reviewer in pr.get("reviewers") or []:
                    remember(reviewer)
                for participant in pr.get("participants") or []:
                    remember(participant.get("user"))

        people = list(found.values())
        people.sort(key=lambda p: (-p["seen"], p["display_name"].lower()))
        return people

    async def repositories(self) -> list[dict]:
        repos = await self._paged(
            f"/repositories/{self._workspace}", {"pagelen": 100, "sort": "-updated_on"}
        )
        return [{"slug": r.get("slug"), "name": r.get("name")} for r in repos]

    async def open_pull_requests(self, repo_slug: str) -> list[dict]:
        """Open and merged PRs, newest first.

        Merged ones matter: a review can legitimately land after the branch is
        merged, and dropping them would lose the story linkage.
        """
        prs = await self._paged(
            f"/repositories/{self._workspace}/{repo_slug}/pullrequests",
            {"state": ["OPEN", "MERGED"], "pagelen": 50},
            limit=100,
        )
        parsed = []
        for pr in prs:
            source = (pr.get("source") or {}).get("branch", {}) or {}
            author = pr.get("author") or {}
            parsed.append(
                {
                    "pr_id": str(pr.get("id")),
                    "repo": repo_slug,
                    "title": pr.get("title"),
                    "description": pr.get("description"),
                    "url": ((pr.get("links") or {}).get("html") or {}).get("href"),
                    "state": pr.get("state"),
                    "created_on": pr.get("created_on"),
                    "branch": source.get("name"),
                    "author_account_id": author.get("account_id") or author.get("uuid"),
                    "jira_key": extract_jira_key(
                        source.get("name"), pr.get("title"), pr.get("description")
                    ),
                }
            )
        return parsed

    async def _put(self, path: str, payload: dict) -> dict:
        await BB_BUDGET.take()
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.put(
                f"{API}{path}",
                headers={**await self._headers(), "Content-Type": "application/json"},
                json=payload,
            )
        if resp.status_code in (401, 403):
            raise BitbucketError(
                "Bitbucket would not let Relay change the reviewers. The OAuth "
                "consumer needs the Pull requests: Write permission."
            )
        if resp.status_code >= 400:
            raise BitbucketError(f"Bitbucket returned {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else {}

    async def pull_request(self, repo: str, pr_id: str) -> dict:
        return await self._get(f"/repositories/{self._workspace}/{repo}/pullrequests/{pr_id}")

    async def set_reviewer(
        self, repo: str, pr_id: str, add_uuid: str | None, remove_uuid: str | None = None
    ) -> dict:
        if not add_uuid and not remove_uuid:
            return {"skipped": "nothing to change"}

        pr = await self.pull_request(repo, pr_id)
        reviewers = pr.get("reviewers") or []
        keep = [
            r
            for r in reviewers
            if (r.get("uuid") or r.get("account_id")) != remove_uuid
        ]

        already = {(r.get("uuid") or r.get("account_id")) for r in keep}
        if add_uuid and add_uuid not in already:
            keep.append({"uuid": add_uuid} if add_uuid.startswith("{") else {"account_id": add_uuid})

        return await self._put(
            f"/repositories/{self._workspace}/{repo}/pullrequests/{pr_id}",
            {"title": pr.get("title") or "", "reviewers": keep},
        )

    async def pr_diffstat(self, repo: str, pr_id: str) -> dict:
        """Lines added+removed and files touched - the complexity input."""
        try:
            values = await self._paged(
                f"/repositories/{self._workspace}/{repo}/pullrequests/{pr_id}/diffstat",
                {"pagelen": 100},
                limit=500,
            )
        except BitbucketError:
            return {}
        lines = sum(
            (v.get("lines_added", 0) or 0) + (v.get("lines_removed", 0) or 0) for v in values
        )
        return {"lines_changed": lines, "files_changed": len(values)}

    async def pr_activity(self, repo: str, pr_id: str, reviewer_uuid: str | None = None) -> dict:
        """Comment and change-request counts - the review-depth input."""
        try:
            entries = await self._paged(
                f"/repositories/{self._workspace}/{repo}/pullrequests/{pr_id}/activity",
                {"pagelen": 50},
                limit=200,
            )
        except BitbucketError:
            return {"comments_left": 0, "change_requests": 0}

        comments = change_requests = 0
        for entry in entries:
            person = (
                (entry.get("comment") or {}).get("user")
                or (entry.get("changes_requested") or {}).get("user")
                or {}
            )
            uuid = person.get("uuid") or person.get("account_id")
            if reviewer_uuid and uuid != reviewer_uuid:
                continue
            if "comment" in entry:
                comments += 1
            if "changes_requested" in entry:
                change_requests += 1
        return {"comments_left": comments, "change_requests": change_requests}


def for_user(user: User) -> BitbucketClient:
    return BitbucketClient(user)


def is_connected(user: User) -> bool:
    return bool(user.bitbucket and user.bitbucket.access)