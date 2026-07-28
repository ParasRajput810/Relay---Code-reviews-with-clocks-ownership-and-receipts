from __future__ import annotations

from datetime import date

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.deps import active_sprint, require_admin
from app.models.entities import (
    EventType,
    Member,
    ReviewStatus,
    Sprint,
    SprintState,
    Story,
    User,
)
from app.services import leaderboard as lb
from app.services import notifier, presenter, scoring
from app.services import recap as recap_svc
from app.services import review_engine as engine

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class ConfigIn(BaseModel):
    sla_hours: int | None = Field(default=None, ge=1, le=336)
    max_hops: int | None = Field(default=None, ge=0, le=10)
    working_days: list[int] | None = None
    timezone: str | None = None
    scoring_weights: dict[str, float] | None = None


class HolidayIn(BaseModel):
    day: date
    label: str | None = None


class MemberIn(BaseModel):
    user_id: str


async def resolve(sprint_id: str | None, fallback: Sprint | None) -> Sprint:
    sprint = await Sprint.get(PydanticObjectId(sprint_id)) if sprint_id else fallback
    if sprint is None:
        raise HTTPException(status_code=404, detail="No sprint selected")
    return sprint

@router.get("/roster")
async def roster(sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)):
    sprint = await resolve(sprint_id, fallback)
    candidates = await engine.candidates_for(sprint)
    users = {u.id: u for u in await User.find({"_id": {"$in": sprint.member_ids(False)}}).to_list()}
    return [
        {
            "id": str(c.user_id),
            "display_name": c.display_name,
            "avatar_url": getattr(users.get(c.user_id), "avatar_url", None),
            "open_reviews": c.open_reviews,
            "max_concurrent": c.max_concurrent,
            "at_capacity": c.open_reviews >= c.max_concurrent,
            "is_active": c.is_active,
            "accepts_reviews": c.accepts_reviews,
        }
        for c in candidates
    ]


@router.get("/users")
async def users():
    people = await User.find_all().sort(User.display_name).to_list()
    return [
        {
            "id": str(u.id),
            "display_name": u.display_name,
            "email": u.email,
            "avatar_url": u.avatar_url,
            "role": str(u.role),
            "is_active": u.is_active,
            "away_until": u.away_until,
            "away_reason": u.away_reason,
            "pending_signin": u.atlassian_account_id.startswith("pending:"),
        }
        for u in people
    ]


@router.post("/roster")
async def add_member(
    body: MemberIn,
    sprint_id: str | None = None,
    fallback: Sprint | None = Depends(active_sprint),
    admin: User = Depends(require_admin),
):
    sprint = await resolve(sprint_id, fallback)
    user = await User.get(PydanticObjectId(body.user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="No such user")

    member = sprint.member(user.id)
    if member:
        member.is_active = True
    else:
        sprint.members.append(Member(user_id=user.id))
    await sprint.save()

    await engine.record(
        type=EventType.MEMBER_ADDED,
        message=f"{user.display_name} joined the sprint",
        sprint_id=sprint.id,
        actor_id=admin.id,
        subject_user_id=user.id,
    )
    return {"added": user.display_name}


@router.delete("/roster/{user_id}")
async def remove_member(
    user_id: str,
    sprint_id: str | None = None,
    fallback: Sprint | None = Depends(active_sprint),
    admin: User = Depends(require_admin),
):
    sprint = await resolve(sprint_id, fallback)
    oid = PydanticObjectId(user_id)
    member = sprint.member(oid)
    if member is None:
        raise HTTPException(status_code=404, detail="That person is not on this sprint")

    member.is_active = False
    await sprint.save()

    user = await User.get(oid)
    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    orphans = [
        {"id": f"{s.id}:{r.slot}", "story": s.jira_key, "slot": r.slot}
        for s in stories
        for r in s.reviews
        if r.assignee_id == oid and r.status == ReviewStatus.ACTIVE
    ]

    await engine.record(
        type=EventType.MEMBER_REMOVED,
        message=f"{user.display_name if user else 'A member'} left the sprint",
        sprint_id=sprint.id,
        actor_id=admin.id,
        subject_user_id=oid,
        is_public=False,
    )
    return {"removed": user.display_name if user else user_id, "orphaned_reviews": orphans}


@router.get("/config")
async def get_config(sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)):
    sprint = await resolve(sprint_id, fallback)
    return {
        "sprint_id": str(sprint.id),
        "sla_hours": sprint.sla_hours,
        "max_hops": sprint.max_hops,
        "working_days": list(sprint.working_days or []),
        "timezone": sprint.timezone,
        "scoring_weights": sprint.scoring_weights or scoring.ScoringWeights().as_dict(),
        "holidays": [
            {"id": d.isoformat(), "day": d.isoformat(), "label": None}
            for d in sorted(sprint.holidays or [])
        ],
        "defaults": scoring.ScoringWeights().as_dict(),
    }


@router.patch("/config")
async def set_config(
    body: ConfigIn, sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)
):
    sprint = await resolve(sprint_id, fallback)
    if body.sla_hours is not None:
        sprint.sla_hours = body.sla_hours
    if body.max_hops is not None:
        sprint.max_hops = body.max_hops
    if body.working_days is not None:
        if not body.working_days:
            raise HTTPException(status_code=400, detail="Pick at least one working day")
        sprint.working_days = body.working_days
    if body.timezone is not None:
        sprint.timezone = body.timezone
    if body.scoring_weights is not None:
        merged = scoring.ScoringWeights().as_dict()
        merged.update(sprint.scoring_weights or {})
        merged.update(body.scoring_weights)
        sprint.scoring_weights = merged
    await sprint.save()
    return await get_config(str(sprint.id), fallback)


@router.post("/holidays")
async def add_holiday(
    body: HolidayIn, sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)
):
    sprint = await resolve(sprint_id, fallback)
    if body.day not in sprint.holidays:
        sprint.holidays.append(body.day)
        await sprint.save()
    return {"added": body.day.isoformat()}


@router.delete("/holidays/{day}")
async def remove_holiday(
    day: str, sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)
):
    sprint = await resolve(sprint_id, fallback)
    target = date.fromisoformat(day)
    sprint.holidays = [d for d in sprint.holidays if d != target]
    await sprint.save()
    return {"removed": day}


@router.get("/escalations")
async def escalations(
    sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)
):
    sprint = await resolve(sprint_id, fallback)
    stories = await Story.find(
        Story.sprint_id == sprint.id, {"reviews.status": ReviewStatus.ESCALATED.value}
    ).to_list()

    cal = engine.calendar_for(sprint)
    weights = engine.weights_for(sprint)
    users = await presenter.user_map(presenter.ids_in(stories))

    out = []
    for story in stories:
        for review in story.reviews:
            if review.status != ReviewStatus.ESCALATED:
                continue
            payload = presenter.review_out(review, story, cal, weights, users)
            payload["story"] = presenter.story_out(story, cal, weights, users)
            payload["held_by"] = [
                presenter.brief(users.get(a.user_id)) for a in review.assignments
            ]
            out.append(payload)
    return out

@router.get("/analytics")
async def analytics(sprint_id: str | None = None, fallback: Sprint | None = Depends(active_sprint)):
    sprint = await resolve(sprint_id, fallback)
    cal = engine.calendar_for(sprint)

    recent = await Sprint.find_all().sort(-Sprint.starts_at).limit(8).to_list()
    trend = []
    for s in reversed(recent):
        trend.append({"sprint": s.name, **await recap_svc.team_stats(s)})
    working = set(sprint.working_days or [0, 1, 2, 3, 4])
    heatmap: dict[str, int] = {}
    for story in await Story.find(Story.sprint_id == sprint.id).to_list():
        for review in story.reviews:
            if review.breach_count and review.deadline_at:
                local = cal.to_local(review.deadline_at)
                if local.weekday() not in working:
                    continue
                key = f"{local.weekday()}:{local.hour}"
                heatmap[key] = heatmap.get(key, 0) + 1

    rows = await lb.standings(sprint)
    bottlenecks = sorted(
        (
            {
                "user": presenter.brief(r["user"]),
                "reviews_completed": r["reviews_completed"],
                "sla_hit_rate": r["sla_hit_rate"],
            }
            for r in rows
            if r["reviews_completed"] >= 2
        ),
        key=lambda r: r["sla_hit_rate"],
    )[:5]

    return {
        "trend": trend,
        "heatmap": heatmap,
        "working_days": sorted(working),
        "bottlenecks": bottlenecks,
        "current": await recap_svc.team_stats(sprint),
    }


@router.post("/sprints/{sprint_id}/close")
async def close_sprint(sprint_id: str):
    sprint = await Sprint.get(PydanticObjectId(sprint_id))
    if sprint is None:
        raise HTTPException(status_code=404, detail="No such sprint")
    if sprint.state == SprintState.CLOSED:
        raise HTTPException(status_code=409, detail="This sprint is already closed")

    rows = await lb.standings(sprint)
    sprint.state = SprintState.CLOSED
    await sprint.save()

    if rows:
        champion = rows[0]
        await engine.record(
            type=EventType.SPRINT_CLOSED,
            message=f"{sprint.name} wrapped - {champion['user'].display_name} took it",
            sprint_id=sprint.id,
            subject_user_id=champion["user"].id,
            payload={"points": champion["points"]},
        )
        await notifier.announce_champion(sprint.name, champion["user"], champion["points"])
    return {"closed": sprint.name}