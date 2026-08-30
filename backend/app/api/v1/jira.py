from __future__ import annotations

import httpx
from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.deps import require_admin
from app.core.security import decrypt
from app.integrations import bitbucket as bb
from app.integrations.bitbucket import BitbucketError
from app.integrations.jira import JiraError, accessible_resources, client_for_user
from app.models.entities import Member, Role, Sprint, SprintState, Story, User
from app.services import jira_sync

router = APIRouter(prefix="/jira", tags=["jira"], dependencies=[Depends(require_admin)])


class ImportIn(BaseModel):
    board_id: str
    sprint_id: str
    sla_hours: int = Field(default=24, ge=1, le=336)
    timezone: str = "UTC"


def bad_gateway(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=str(exc))


@router.get("/status")
async def status(user: User = Depends(require_admin)):
    jira_ok, jira_detail, cloud_id = False, "", None
    try:
        jira = await client_for_user(user)
        await jira.boards()
        jira_ok, cloud_id = True, jira._cloud
    except (JiraError, Exception) as exc:
        jira_detail = str(exc)

    try:
        sites = await accessible_resources(user)
    except Exception as exc:
        sites = [{"error": str(exc)}]

    granted = (user.tokens.scopes or "") if user.tokens else ""
    have = set(granted.split())
    required = {
        "read:board-scope:jira-software",
        "read:sprint:jira-software",
        "read:issue:jira",
        "read:project:jira",
    }
    missing = sorted(required - have)

    bb_available = settings.bitbucket_configured
    bb_connected = bb.is_connected(user)
    bb_ok, bb_detail = False, ""

    if not bb_available:
        bb_detail = (
            "Bitbucket is not set up on this server. An admin needs to add "
            "BITBUCKET_WORKSPACE, BITBUCKET_CLIENT_ID and BITBUCKET_CLIENT_SECRET."
        )
    elif not bb_connected:
        bb_detail = "You have not connected your Bitbucket account yet."
    else:
        try:
            await bb.for_user(user).check()
            bb_ok = True
        except BitbucketError as exc:
            bb_detail = str(exc)

    sprints = await Sprint.find(Sprint.jira_sprint_id != None).to_list()  # noqa: E711
    return {
        "connected": jira_ok,
        "detail": jira_detail,
        "cloud_id": cloud_id,
        "granted_scopes": sorted(have),
        "missing_scopes": missing,
        "stored_cloud_id": user.tokens.cloud_id if user.tokens else None,
        "accessible_sites": sites,
        "bitbucket_available": bb_available,
        "bitbucket_connected": bb_ok,
        "bitbucket_detail": bb_detail,
        "bitbucket_workspace": settings.BITBUCKET_WORKSPACE or None,
        "bitbucket_username": user.bitbucket.username if user.bitbucket else None,
        "jira_writeback": settings.JIRA_WRITEBACK,
        "imported_sprints": [
            {"id": str(s.id), "name": s.name, "state": str(s.state)} for s in sprints
        ],
        "story_count": await Story.find_all().count(),
    }


@router.get("/diagnose")
async def diagnose(user: User = Depends(require_admin)):
    

    if not user.tokens or not user.tokens.access:
        return {"error": "No Atlassian token stored. Sign in again."}

    token = decrypt(user.tokens.access)
    cloud = user.tokens.cloud_id
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    probes = [
        ("identity", "read:me", "https://api.atlassian.com/me"),
        (
            "platform: myself",
            "read:user:jira",
            f"https://api.atlassian.com/ex/jira/{cloud}/rest/api/3/myself",
        ),
        (
            "platform: projects",
            "read:project:jira",
            f"https://api.atlassian.com/ex/jira/{cloud}/rest/api/3/project/search?maxResults=1",
        ),
        (
            "software: boards",
            "read:board-scope:jira-software",
            f"https://api.atlassian.com/ex/jira/{cloud}/rest/agile/1.0/board?maxResults=1",
        ),
        (
            "software: sprint issues",
            "read:jql:jira",
            f"https://api.atlassian.com/ex/jira/{cloud}/rest/agile/1.0/sprint/3573/issue?maxResults=1",
        ),
    ]

    results = []
    async with httpx.AsyncClient(timeout=20) as client:
        for name, scope, url in probes:
            try:
                resp = await client.get(url, headers=headers)
                results.append(
                    {
                        "check": name,
                        "needs": scope,
                        "status": resp.status_code,
                        "ok": resp.status_code < 400,
                        "body": resp.text[:180],
                    }
                )
            except Exception as exc:
                results.append(
                    {"check": name, "needs": scope, "status": 0, "ok": False, "body": str(exc)}
                )

    site_scopes: list[str] = []
    try:
        for site in await accessible_resources(user):
            if site.get("id") == cloud:
                site_scopes = site.get("scopes") or []
    except Exception:
        pass
    requested = set(settings.atlassian_scopes.split())
    granted_now = set((user.tokens.scopes or "").split())

    return {
        "cloud_id": cloud,
        "requested_scopes": sorted(requested),
        "token_scopes": sorted(granted_now),
        "requested_but_not_granted": sorted(requested - granted_now),
        "site_scopes": sorted(site_scopes),
        "probes": results,
    }


@router.get("/rate-budget")
async def rate_budget(_: User = Depends(require_admin)):
    from app.core.ratelimit import snapshot

    return snapshot()


@router.get("/people/debug")
async def people_debug(q: str = "", user: User = Depends(require_admin)):
    try:
        jira = await client_for_user(user)
    except JiraError as exc:
        return {"error": str(exc)}

    cloud = jira._cloud
    base = f"https://api.atlassian.com/ex/jira/{cloud}/rest/api/3"
    probes = [
        ("users/search", f"{base}/users/search", {"maxResults": 5}),
        ("user/search", f"{base}/user/search", {"query": q or ".", "maxResults": 5}),
        (
            "assignable/multiProjectSearch",
            f"{base}/user/assignable/multiProjectSearch",
            {"query": q, "maxResults": 5},
        ),
    ]



    token = decrypt(user.tokens.access)
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    results = []
    async with httpx.AsyncClient(timeout=20) as client:
        for name, url, params in probes:
            try:
                resp = await client.get(url, headers=headers, params=params)
                body = resp.json() if resp.status_code < 400 else resp.text[:200]
                results.append(
                    {
                        "route": name,
                        "status": resp.status_code,
                        "count": len(body) if isinstance(body, list) else 0,
                        "sample": [
                            p.get("displayName")
                            for p in (body if isinstance(body, list) else [])[:5]
                        ],
                        "error": body if not isinstance(body, list) else None,
                    }
                )
            except Exception as exc:
                results.append({"route": name, "status": 0, "error": str(exc)})

    return {"cloud_id": cloud, "probes": results}


@router.get("/boards")
async def boards(project: str | None = None, user: User = Depends(require_admin)):
    try:
        jira = await client_for_user(user)
        out = []
        for b in await jira.boards():
            location = b.get("location") or {}
            key = location.get("projectKey")
            name = location.get("projectName") or location.get("displayName")
            if project and project.lower() not in (
                f"{key or ''} {name or ''}".lower()
            ):
                continue
            out.append(
                {
                    "id": str(b.get("id")),
                    "name": b.get("name"),
                    "type": b.get("type"),
                    "project_key": key,
                    "project_name": name,
                }
            )
        out.sort(key=lambda b: ((b["project_name"] or "~"), b["name"] or ""))
        return out
    except JiraError as exc:
        raise bad_gateway(exc) from exc


@router.get("/projects")
async def projects(user: User = Depends(require_admin)):
    try:
        jira = await client_for_user(user)
        seen: dict[str, dict] = {}
        for b in await jira.boards():
            location = b.get("location") or {}
            key = location.get("projectKey")
            if not key:
                continue
            entry = seen.setdefault(
                key,
                {
                    "key": key,
                    "name": location.get("projectName") or location.get("displayName") or key,
                    "boards": 0,
                },
            )
            entry["boards"] += 1
        return sorted(seen.values(), key=lambda p: p["name"].lower())
    except JiraError as exc:
        raise bad_gateway(exc) from exc


@router.get("/boards/{board_id}/sprints")
async def sprints(board_id: str, user: User = Depends(require_admin)):
    try:
        jira = await client_for_user(user)
        return [
            {
                "id": str(s.get("id")),
                "name": s.get("name"),
                "state": s.get("state"),
                "start": s.get("startDate"),
                "end": s.get("endDate"),
            }
            for s in await jira.sprints(board_id)
        ]
    except JiraError as exc:
        raise bad_gateway(exc) from exc


@router.post("/import")
async def import_sprint(body: ImportIn, user: User = Depends(require_admin)):
    try:
        jira = await client_for_user(user)
        sprint, report = await jira_sync.import_sprint(
            jira, body.board_id, body.sprint_id,
            sla_hours=body.sla_hours, timezone_name=body.timezone,
        )
        if not sprint.site_url:
            sprint.site_url = await jira.site_url()
            await sprint.save()
        client = bb.for_user(user) if bb.is_connected(user) else None
        await jira_sync.reconcile(jira, sprint, report, client)
        return {"sprint_id": str(sprint.id), **report.as_dict()}
    except JiraError as exc:
        raise bad_gateway(exc) from exc


@router.post("/sync")
async def sync(user: User = Depends(require_admin)):
    try:
        jira = await client_for_user(user)
        client = bb.for_user(user) if bb.is_connected(user) else None
        return (await jira_sync.sync_active(jira, client)).as_dict()
    except JiraError as exc:
        raise bad_gateway(exc) from exc


class AddStoryIn(BaseModel):
    jira_key: str = Field(min_length=3, max_length=32)


@router.post("/stories")
async def add_story(body: AddStoryIn, user: User = Depends(require_admin)):

    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    if sprint is None:
        raise HTTPException(
            status_code=409, detail="Import a sprint before adding stories to it"
        )

    key = body.jira_key.strip().upper()
    try:
        jira = await client_for_user(user)
        client = bb.for_user(user) if bb.is_connected(user) else None
        report = await jira_sync.import_single_story(jira, sprint, key, client)
        return {"sprint": sprint.name, **report.as_dict()}
    except JiraError as exc:
        raise bad_gateway(exc) from exc


@router.get("/people")
async def people(q: str = "", user: User = Depends(require_admin)):

    merged: dict[str, dict] = {}
    sources: list[str] = []
    problems: list[str] = []

    def merge(entry: dict, source: str) -> None:
        key = entry["account_id"]
        existing = merged.setdefault(
            key, {**entry, "sources": [], "roles": entry.get("roles", [])}
        )
        if source not in existing["sources"]:
            existing["sources"].append(source)
        existing["email"] = existing.get("email") or entry.get("email")
        existing["avatar_url"] = existing.get("avatar_url") or entry.get("avatar_url")

    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    jira = None
    try:
        jira = await client_for_user(user)
    except JiraError as exc:
        problems.append(f"Jira: {exc}")

    if jira is not None:
        def from_jira(person: dict) -> dict:
            return {
                "account_id": person.get("accountId"),
                "display_name": person.get("displayName") or "Unknown",
                "email": person.get("emailAddress"),
                "avatar_url": (person.get("avatarUrls") or {}).get("48x48"),
                "roles": [],
            }

        directory = await jira.search_users(q)
        for person in directory:
            if person.get("accountId") and person.get("accountType", "atlassian") == "atlassian":
                merge(from_jira(person), "jira directory")
        if directory:
            sources.append("jira directory")

        project_key = None
        if sprint is not None:
            first = await Story.find(Story.sprint_id == sprint.id).first_or_none()
            if first and "-" in first.jira_key:
                project_key = first.jira_key.split("-")[0]
        if project_key:
            for person in await jira.project_users(project_key, q):
                if person.get("accountId"):
                    merge(from_jira(person), "jira project")
            if "jira project" not in sources:
                sources.append("jira project")

        if sprint is not None and sprint.jira_sprint_id:
            try:
                for person in await jira_sync.people_on_sprint(jira, sprint):
                    merge(person, "jira sprint")
                if "jira sprint" not in sources:
                    sources.append("jira sprint")
            except JiraError:
                pass

        if not any(s.startswith("jira") for s in sources):
            problems.append(
                "Jira would not share its user list with this token. People who "
                "have touched the sprint still appear; anyone else can be added "
                "by hand."
            )

    if bb.is_connected(user):
        client = bb.for_user(user)
        try:
            for person in await client.workspace_members():
                merge(person, "bitbucket")
            sources.append("bitbucket workspace")
        except BitbucketError:
            try:
                for person in await client.people_from_activity():
                    merge(person, "bitbucket")
                sources.append("bitbucket pull requests")
            except BitbucketError as exc:
                problems.append(f"Bitbucket: {exc}")
    else:
        problems.append("Bitbucket is not connected.")

    relay_users = await User.find_all().to_list()
    by_atlassian = {u.atlassian_account_id: u for u in relay_users}
    by_bitbucket = {u.bitbucket_uuid: u for u in relay_users if u.bitbucket_uuid}
    by_email = {u.email.lower(): u for u in relay_users if u.email}
    by_name = {u.display_name.lower(): u for u in relay_users}

    out = []
    for entry in merged.values():
        existing = (
            by_atlassian.get(entry["account_id"])
            or by_bitbucket.get(entry["account_id"])
            or (by_email.get((entry.get("email") or "").lower()) if entry.get("email") else None)
            or by_name.get(entry["display_name"].lower())
        )
        out.append(
            {
                "account_id": entry["account_id"],
                "display_name": entry["display_name"],
                "nickname": entry.get("email") or ", ".join(entry.get("roles", [])) or None,
                "avatar_url": entry.get("avatar_url"),
                "email": entry.get("email"),
                "roles": entry.get("roles", []),
                "sources": entry["sources"],
                "in_relay": existing is not None,
                "relay_id": str(existing.id) if existing else None,
                "role": str(existing.role) if existing else None,
            }
        )
    if q:
        needle = q.lower()
        out = [
            p
            for p in out
            if needle in p["display_name"].lower()
            or needle in (p.get("email") or "").lower()
        ]

    out.sort(key=lambda p: (p["in_relay"], p["display_name"].lower()))
    return {"sources": sources, "problems": problems, "people": out[:60]}


class AddPeopleIn(BaseModel):
    account_ids: list[str] = Field(min_length=1)
    role: str = "member"
    add_to_sprint: bool = True


@router.post("/people/add")
async def add_people(body: AddPeopleIn, admin: User = Depends(require_admin)):

    catalogue = await people("", admin)
    wanted = set(body.account_ids)
    role = Role.ADMIN if body.role == "admin" else Role.MEMBER

    sprint = (
        await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
        if body.add_to_sprint
        else None
    )

    created, existing_names, rostered = [], [], 0
    for entry in catalogue["people"]:
        if entry["account_id"] not in wanted:
            continue

        user = None
        if entry["relay_id"]:
            user = await User.get(PydanticObjectId(entry["relay_id"]))

        if user is None:
            is_jira = "jira" in entry["sources"]
            user = User(
                atlassian_account_id=(
                    entry["account_id"] if is_jira else f"bitbucket:{entry['account_id']}"
                ),
                display_name=entry["display_name"],
                email=entry.get("email"),
                avatar_url=entry.get("avatar_url"),
                bitbucket_uuid=(
                    entry["account_id"] if "bitbucket" in entry["sources"] else None
                ),
                role=role,
            )
            await user.insert()
            created.append(user.display_name)
        else:
            existing_names.append(user.display_name)

        if sprint is not None and sprint.member(user.id) is None:
            sprint.members.append(Member(user_id=user.id))
            rostered += 1

    if sprint is not None and rostered:
        await sprint.save()

    return {
        "created": created,
        "already_present": existing_names,
        "added_to_sprint": rostered,
        "sprint": sprint.name if sprint else None,
    }


@router.get("/bitbucket/members")
async def bitbucket_members(user: User = Depends(require_admin)):
    if not bb.is_connected(user):
        raise HTTPException(
            status_code=409, detail="Connect your Bitbucket account first"
        )

    client = bb.for_user(user)
    source = "workspace"
    try:
        members = await client.workspace_members()
    except BitbucketError:
        source = "pull requests"
        try:
            members = await client.people_from_activity()
        except BitbucketError as exc:
            raise bad_gateway(exc) from exc

    known = {
        u.bitbucket_uuid: u
        for u in await User.find(User.bitbucket_uuid != None).to_list()  
    }
    by_name = {u.display_name.lower(): u for u in await User.find_all().to_list()}

    out = []
    for member in members:
        existing = known.get(member["account_id"]) or by_name.get(
            member["display_name"].lower()
        )
        out.append(
            {
                **member,
                "in_relay": existing is not None,
                "relay_id": str(existing.id) if existing else None,
                "role": str(existing.role) if existing else None,
            }
        )
    out.sort(key=lambda m: (m["in_relay"], m["display_name"].lower()))
    return {"source": source, "people": out}


class ImportMembersIn(BaseModel):
    account_ids: list[str] = Field(min_length=1)
    add_to_sprint: bool = True


@router.post("/bitbucket/members/import")
async def import_members(body: ImportMembersIn, user: User = Depends(require_admin)):

    if not bb.is_connected(user):
        raise HTTPException(status_code=409, detail="Connect your Bitbucket account first")

    try:
        members = await bb.for_user(user).workspace_members()
    except BitbucketError as exc:
        raise bad_gateway(exc) from exc

    wanted = set(body.account_ids)
    sprint = (
        await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
        if body.add_to_sprint
        else None
    )

    created, rostered, skipped = [], 0, []
    for member in members:
        if member["account_id"] not in wanted:
            continue

        existing = await User.find_one(User.bitbucket_uuid == member["account_id"])
        if existing is None:
            existing = await User.find_one(
                User.display_name == member["display_name"]
            )

        if existing is None:
            existing = User(
                atlassian_account_id=f"bitbucket:{member['account_id']}",
                display_name=member["display_name"],
                avatar_url=member.get("avatar_url"),
                bitbucket_uuid=member["account_id"],
                role=Role.MEMBER,
            )
            await existing.insert()
            created.append(existing.display_name)
        else:
            if not existing.bitbucket_uuid:
                existing.bitbucket_uuid = member["account_id"]
                await existing.save()
            skipped.append(existing.display_name)

        if sprint is not None and sprint.member(existing.id) is None:
            sprint.members.append(Member(user_id=existing.id))
            rostered += 1

    if sprint is not None and rostered:
        await sprint.save()

    return {
        "created": created,
        "already_present": skipped,
        "added_to_sprint": rostered,
        "sprint": sprint.name if sprint else None,
    }