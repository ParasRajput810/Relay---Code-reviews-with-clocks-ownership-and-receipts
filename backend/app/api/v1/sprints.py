from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.core.deps import active_sprint, current_user, require_admin
from app.models.entities import Event, Sprint, Story, User
from app.services import leaderboard as lb
from app.services import presenter
from app.services import recap as recap_svc
from app.services import review_engine as engine
from app.services import sla_clock as clock

router = APIRouter(prefix="/sprints", tags=["sprints"])


async def resolve(sprint_id: str | None, fallback: Sprint | None) -> Sprint:
    sprint = await Sprint.get(PydanticObjectId(sprint_id)) if sprint_id else fallback
    if sprint is None:
        raise HTTPException(status_code=404, detail="No active sprint yet")
    return sprint


def row_out(row: dict | None) -> dict | None:
    if not row:
        return None
    return {
        "rank": row["rank"],
        "previous_rank": row.get("previous_rank"),
        "movement": row.get("movement", 0),
        "user": presenter.brief(row["user"]),
        "points": row["points"],
        "reviews_completed": row["reviews_completed"],
        "sla_hit_rate": row["sla_hit_rate"],
        "avg_speed_ratio": row["avg_speed_ratio"],
        "rescues": row["rescues"],
        "badges": row["badges"],
    }


@router.get("")
async def list_sprints(_: User = Depends(current_user)):
    sprints = await Sprint.find_all().sort(-Sprint.starts_at).to_list()
    return [presenter.sprint_out(s) for s in sprints]


@router.get("/current")
async def current(sprint: Sprint | None = Depends(active_sprint), _: User = Depends(current_user)):
    return presenter.sprint_out(sprint) if sprint else None


@router.get("/board")
async def board(
    sprint_id: str | None = None,
    fallback: Sprint | None = Depends(active_sprint),
    viewer: User = Depends(current_user),
):
    sprint = await resolve(sprint_id, fallback)
    stories = await Story.find(Story.sprint_id == sprint.id).sort(Story.jira_key).to_list()
    cal = engine.calendar_for(sprint)
    weights = engine.weights_for(sprint)
    users = await presenter.user_map(presenter.ids_in(stories))

    payload = [
        presenter.story_out(s, cal, weights, users, sprint=sprint, viewer=viewer)
        for s in stories
    ]
    payload.sort(key=lambda s: (not s["blocked_on_review"], s["jira_key"]))

    return {
        "sprint": presenter.sprint_out(sprint),
        "stories": payload,
        "paused": not cal.is_working_moment(clock.utcnow()),
    }


@router.get("/leaderboard")
async def leaderboard(
    sprint_id: str | None = None,
    fallback: Sprint | None = Depends(active_sprint),
    _: User = Depends(require_admin),
):
    sprint = await resolve(sprint_id, fallback)
    rows = await lb.standings_with_movement(sprint)
    return {
        "sprint_id": str(sprint.id),
        "sprint_name": sprint.name,
        "generated_at": clock.utcnow(),
        "rows": [row_out(r) for r in rows],
    }


@router.get("/activity")
async def activity(
    sprint_id: str | None = None,
    limit: int = 40,
    fallback: Sprint | None = Depends(active_sprint),
    user: User = Depends(current_user),
):
    sprint = await resolve(sprint_id, fallback)
    query: dict = {"sprint_id": sprint.id}
    if not user.is_admin:
        query["is_public"] = True

    events = await Event.find(query).sort(-Event.created_at).limit(min(limit, 200)).to_list()
    users = await presenter.user_map(
        [e.actor_id for e in events], [e.subject_user_id for e in events]
    )
    return [
        {
            "id": str(e.id),
            "type": str(e.type),
            "message": e.message,
            "created_at": e.created_at,
            "actor": presenter.brief(users.get(e.actor_id)),
            "subject_user": presenter.brief(users.get(e.subject_user_id)),
            "story_id": str(e.story_id) if e.story_id else None,
            "payload": e.payload,
        }
        for e in events
    ]


@router.get("/recap")
async def recap(
    sprint_id: str | None = None,
    fallback: Sprint | None = Depends(active_sprint),
    _: User = Depends(require_admin),
):
    sprint = await resolve(sprint_id, fallback)
    data = await recap_svc.build_recap(sprint)
    cal = engine.calendar_for(sprint)
    weights = engine.weights_for(sprint)
    carried = data["carried_over"]
    users = await presenter.user_map(presenter.ids_in(carried))

    return {
        "sprint": presenter.sprint_out(sprint),
        "champion": row_out(data["champion"]),
        "podium": [row_out(r) for r in data["podium"]],
        "awards": [
            {
                "code": a["code"],
                "title": a["title"],
                "user": presenter.brief(a["user"]),
                "value": a["value"],
                "detail": a["detail"],
            }
            for a in data["awards"]
        ],
        "team_stats": data["team_stats"],
        "comparison": data["comparison"],
        "carried_over": [presenter.story_out(s, cal, weights, users) for s in carried],
    }