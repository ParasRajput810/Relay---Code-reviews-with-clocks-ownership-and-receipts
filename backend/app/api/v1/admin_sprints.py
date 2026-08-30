from __future__ import annotations

from datetime import UTC, datetime

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.deps import require_admin
from app.models.entities import (
    Event,
    EventType,
    Member,
    ReviewStatus,
    Role,
    ScoreEntry,
    Sprint,
    SprintState,
    Story,
    User,
    UserBadge,
)
from app.services import presenter
from app.services import review_engine as engine
from app.services import sla_clock as clock

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class PauseIn(BaseModel):
    reason: str | None = Field(default=None, max_length=280)


class RoleIn(BaseModel):
    role: Role


class NewUserIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    email: str | None = None
    role: Role = Role.MEMBER
    add_to_sprint: bool = True


class AwayIn(BaseModel):
    until: str | None = None          # ISO date/datetime, or null to clear
    reason: str | None = Field(default=None, max_length=140)


async def _sprint(sprint_id: str) -> Sprint:
    sprint = await Sprint.get(PydanticObjectId(sprint_id))
    if sprint is None:
        raise HTTPException(status_code=404, detail="No sprint with that id")
    return sprint

@router.get("/sprints")
async def list_sprints():
    sprints = await Sprint.find_all().sort(-Sprint.starts_at).to_list()
    out = []
    for sprint in sprints:
        out.append(
            {
                **presenter.sprint_out(sprint),
                "story_count": await Story.find(Story.sprint_id == sprint.id).count(),
            }
        )
    return out


@router.post("/sprints/{sprint_id}/activate")
async def activate(sprint_id: str, admin: User = Depends(require_admin)):
    sprint = await _sprint(sprint_id)

    for other in await Sprint.find(Sprint.state == SprintState.ACTIVE).to_list():
        if other.id != sprint.id:
            other.state = SprintState.CLOSED
            await other.save()

    sprint.state = SprintState.ACTIVE
    await sprint.save()

    await engine.record(
        type=EventType.SPRINT_IMPORTED,
        message=f"{sprint.name} is now the active sprint",
        sprint_id=sprint.id,
        actor_id=admin.id,
    )
    return {"active": sprint.name, "id": str(sprint.id)}


@router.delete("/sprints/{sprint_id}")
async def remove_sprint(
    sprint_id: str, keep_scores: bool = True, admin: User = Depends(require_admin)
):
    sprint = await _sprint(sprint_id)
    name = sprint.name

    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    for story in stories:
        await story.delete()

    await Event.find(Event.sprint_id == sprint.id).delete()

    if not keep_scores:
        await ScoreEntry.find(ScoreEntry.sprint_id == sprint.id).delete()
        await UserBadge.find(UserBadge.sprint_id == sprint.id).delete()

    await sprint.delete()

    await engine.record(
        type=EventType.SPRINT_REMOVED,
        message=f"{name} was removed",
        actor_id=admin.id,
        payload={"stories_removed": len(stories), "scores_kept": keep_scores},
        is_public=False,
    )
    return {
        "removed": name,
        "stories_removed": len(stories),
        "scores_kept": keep_scores,
    }


@router.post("/sprints/{sprint_id}/pause")
async def pause(sprint_id: str, body: PauseIn, admin: User = Depends(require_admin)):
    sprint = await _sprint(sprint_id)
    if sprint.is_paused:
        raise HTTPException(status_code=409, detail="This sprint is already paused")

    sprint.is_paused = True
    sprint.paused_at = clock.utcnow()
    sprint.paused_by = admin.id
    sprint.pause_reason = (body.reason or "").strip() or None
    await sprint.save()

    await engine.record(
        type=EventType.SPRINT_PAUSED,
        message=f"Clocks paused - {sprint.pause_reason or 'no reason given'}",
        sprint_id=sprint.id,
        actor_id=admin.id,
        payload={"reason": sprint.pause_reason},
    )
    return {"paused": True, "reason": sprint.pause_reason}


@router.post("/sprints/{sprint_id}/resume")
async def resume(sprint_id: str, admin: User = Depends(require_admin)):

    sprint = await _sprint(sprint_id)
    if not sprint.is_paused:
        raise HTTPException(status_code=409, detail="This sprint is not paused")

    now = clock.utcnow()
    paused_at = sprint.paused_at
    if paused_at is not None and paused_at.tzinfo is None:
        

        paused_at = paused_at.replace(tzinfo=UTC)

    cal = engine.calendar_for(sprint)
    frozen_seconds = (
        clock.working_seconds_between(paused_at, now, cal) if paused_at else 0
    )

    adjusted = 0
    if frozen_seconds:
        

        for story in await Story.find(Story.sprint_id == sprint.id).to_list():
            touched = False
            for review in story.reviews:
                if review.status == ReviewStatus.ACTIVE and review.started_at:
                    started = review.started_at
                    if started.tzinfo is None:
                        from datetime import UTC as _UTC

                        started = started.replace(tzinfo=_UTC)
                    # Push the start forward: the frozen stretch never happened.
                    review.started_at = clock.add_working_seconds(
                        started, frozen_seconds, cal
                    )
                    review.deadline_at = clock.deadline_for(
                        review.started_at, review.sla_hours, cal
                    )
                    touched = True
                    adjusted += 1
            if touched:
                await story.save()

    sprint.is_paused = False
    sprint.paused_at = None
    sprint.paused_by = None
    sprint.pause_reason = None
    await sprint.save()

    await engine.record(
        type=EventType.SPRINT_RESUMED,
        message=f"Clocks resumed - {adjusted} review(s) had their deadline extended",
        sprint_id=sprint.id,
        actor_id=admin.id,
        payload={"frozen_hours": round(frozen_seconds / 3600, 2), "adjusted": adjusted},
    )
    return {
        "paused": False,
        "frozen_hours": round(frozen_seconds / 3600, 2),
        "reviews_adjusted": adjusted,
    }


class WebhookIn(BaseModel):
    webhook: str = Field(default="", max_length=1000)


async def _active_sprint_or_404() -> Sprint:
    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    if sprint is None:
        raise HTTPException(status_code=404, detail="No active sprint")
    return sprint


@router.get("/teams")
async def teams_status(_: User = Depends(require_admin)):
    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    configured = bool(sprint and sprint.teams_webhook)
    return {
        "configured": configured,
        "sprint": sprint.name if sprint else None,
        "hint": (
            "In Teams: open the channel -> More options -> Workflows -> "
            "'Post to a channel when a webhook request is received' -> copy the "
            "URL it generates."
        ),
    }


@router.put("/teams")
async def set_teams_webhook(body: WebhookIn, admin: User = Depends(require_admin)):
    from app.core.security import encrypt
    from app.integrations import teams

    sprint = await _active_sprint_or_404()
    url = body.webhook.strip()

    if not url:
        sprint.teams_webhook = None
        await sprint.save()
        return {"configured": False, "verified": False}

    # Validate and prove it works before saving, so a bad URL is never stored.
    ok, error = await teams.send_to(
        url,
        teams.Message(
            template="verify",
            title="Relay is connected",
            text=f"Review notifications for {sprint.name} will arrive here.",
            private=False,
        ),
    )
    if not ok:
        raise HTTPException(status_code=400, detail=error or "Teams rejected the webhook")

    sprint.teams_webhook = encrypt(url)
    await sprint.save()
    return {"configured": True, "verified": True}


@router.post("/teams/test")
async def test_teams_webhook(admin: User = Depends(require_admin)):
    from app.core.security import decrypt
    from app.integrations import teams

    sprint = await _active_sprint_or_404()
    if not sprint.teams_webhook:
        raise HTTPException(status_code=409, detail="No webhook set for this sprint")

    ok, error = await teams.send_to(
        decrypt(sprint.teams_webhook),
        teams.Message(
            template="test",
            title="Relay test message",
            text=f"Sent by {admin.display_name}. If you see this, Teams is wired up.",
            private=False,
        ),
    )
    if not ok:
        raise HTTPException(status_code=502, detail=error or "Teams rejected the message")
    return {"sent": True}


@router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: User = Depends(require_admin)):
    user = await User.get(PydanticObjectId(user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="No such user")
    if user.id == admin.id and body.role != Role.ADMIN:
        raise HTTPException(
            status_code=400,
            detail="You cannot remove your own admin access - ask another admin",
        )

    remaining = await User.find(User.role == Role.ADMIN).count()
    if user.is_admin and body.role != Role.ADMIN and remaining <= 1:
        raise HTTPException(
            status_code=400, detail="This is the only admin. Promote someone else first."
        )

    previous = str(user.role)
    user.role = body.role
    await user.save()

    await engine.record(
        type=EventType.ROLE_CHANGED,
        message=f"{user.display_name} is now {body.role}",
        actor_id=admin.id,
        subject_user_id=user.id,
        payload={"from": previous, "to": str(body.role)},
        is_public=False,
    )
    return {"user": user.display_name, "role": str(user.role)}


@router.patch("/users/{user_id}/away")
async def set_away(user_id: str, body: AwayIn, admin: User = Depends(require_admin)):
    

    user = await User.get(PydanticObjectId(user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="No such user")

    if body.until:
        try:
            parsed = datetime.fromisoformat(body.until.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Unreadable date") from exc
        user.away_until = parsed
        user.away_reason = (body.reason or "").strip() or None
    else:
        user.away_until = None
        user.away_reason = None
    await user.save()

    moved = await engine.reassign_away_members() if user.is_away else []

    await engine.record(
        type=EventType.MEMBER_AWAY,
        message=(
            f"{user.display_name} is away until {user.away_until:%d %b}"
            if user.is_away
            else f"{user.display_name} is back"
        ),
        actor_id=admin.id,
        subject_user_id=user.id,
        is_public=False,
    )
    return {
        "user": user.display_name,
        "away_until": user.away_until,
        "reviews_reassigned": len(moved),
    }

@router.post("/users")
async def create_user(body: NewUserIn, admin: User = Depends(require_admin)):
    name = body.display_name.strip()
    email = (body.email or "").strip().lower() or None

    if email:
        clash = await User.find_one(User.email == email)
        if clash:
            raise HTTPException(
                status_code=409,
                detail=f"{clash.display_name} already uses that email address",
            )

    handle = email or name.lower().replace(" ", ".")
    user = User(
        atlassian_account_id=f"pending:{handle}",
        display_name=name,
        email=email,
        role=body.role,
    )
    await user.insert()

    sprint = None
    if body.add_to_sprint:
        sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
        if sprint is not None and sprint.member(user.id) is None:
            sprint.members.append(Member(user_id=user.id))
            await sprint.save()

    await engine.record(
        type=EventType.MEMBER_ADDED,
        message=f"{user.display_name} was added",
        sprint_id=sprint.id if sprint else None,
        actor_id=admin.id,
        subject_user_id=user.id,
        is_public=False,
    )
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "email": user.email,
        "role": str(user.role),
        "added_to_sprint": sprint.name if sprint else None,
        "pending_signin": True,
    }


@router.delete("/users/{user_id}")
async def delete_user(user_id: str, admin: User = Depends(require_admin)):  

    user = await User.get(PydanticObjectId(user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="No such user")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot remove yourself")

    has_history = await ScoreEntry.find(ScoreEntry.user_id == user.id).count()
    name = user.display_name

    for sprint in await Sprint.find_all().to_list():
        member = sprint.member(user.id)
        if member:
            sprint.members = [m for m in sprint.members if m.user_id != user.id]
            await sprint.save()

    if has_history:
        user.is_active = False
        user.accepts_reviews = False
        await user.save()
        return {"deactivated": name, "reason": "they have scoring history to preserve"}

    await user.delete()
    return {"removed": name}