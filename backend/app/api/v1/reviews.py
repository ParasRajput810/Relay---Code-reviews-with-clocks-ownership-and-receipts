from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.deps import active_sprint, current_user, require_admin
from app.models.entities import ReviewStatus, Sprint, Story, User
from app.models.entities import Story as StoryDoc
from app.services import notifier, presenter, recap
from app.services import review_engine as engine

router = APIRouter(prefix="/reviews", tags=["reviews"])


def split(review_id: str) -> tuple[PydanticObjectId, int]:
    try:
        story_id, slot = review_id.split(":")
        return PydanticObjectId(story_id), int(slot)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Malformed review id") from exc


async def load(review_id: str):
    story_id, slot = split(review_id)
    story = await Story.get(story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="That story no longer exists")
    review = story.review(slot)
    if review is None:
        raise HTTPException(status_code=404, detail="That review no longer exists")
    sprint = await Sprint.get(story.sprint_id) if story.sprint_id else None
    return story, review, sprint


@router.get("/mine")
async def my_reviews(user: User = Depends(current_user)):
    stories = await Story.find(
        {
            "reviews": {
                "$elemMatch": {
                    "assignee_id": user.id,
                    "status": {
                        "$in": [ReviewStatus.ACTIVE.value, ReviewStatus.ESCALATED.value]
                    },
                }
            }
        }
    ).to_list()

    sprints = {s.id: s for s in await Sprint.find_all().to_list()}
    users = await presenter.user_map(presenter.ids_in(stories))

    out = []
    for story in stories:
        sprint = sprints.get(story.sprint_id)
        cal = engine.calendar_for(sprint)
        weights = engine.weights_for(sprint)
        for review in story.reviews:
            if review.assignee_id != user.id:
                continue
            if review.status not in (ReviewStatus.ACTIVE, ReviewStatus.ESCALATED):
                continue
            payload = presenter.review_out(review, story, cal, weights, users)
            payload["story"] = presenter.story_out(story, cal, weights, users)
            out.append(payload)

    out.sort(key=lambda r: (r["sla"] or {}).get("remaining_seconds", 10**9))
    return out


@router.post("/{review_id}/complete")
async def complete(
    review_id: str,
    comments_left: int | None = None,
    change_requests: int | None = None,
    user: User = Depends(current_user),
):
    story, review, sprint = await load(review_id)
    if review.assignee_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="This review is assigned to someone else")
    if review.status == ReviewStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="This review is already complete")

    result = await engine.complete_review(
        story, review, sprint,
        comments_left=comments_left, change_requests=change_requests,
    )
    badges = await recap.evaluate_badges(story, review)
    await notifier.dispatch(result)
    return {
        "action": result.action,
        "points": result.points,
        "detail": result.detail,
        "badges_earned": badges,
        "receipt": review.score_receipt,
    }


@router.post("/{review_id}/rescue")
async def rescue(review_id: str, user: User = Depends(current_user)):
    story, review, sprint = await load(review_id)
    if review.status not in (ReviewStatus.ACTIVE, ReviewStatus.ESCALATED):
        raise HTTPException(status_code=409, detail="This review is not available to pick up")
    if review.assignee_id == user.id:
        raise HTTPException(status_code=409, detail="This review is already yours")
    try:
        result = await engine.rescue(story, review, sprint, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await notifier.dispatch(result)
    return {"action": result.action, "detail": result.detail}


@router.get("/available/rescues")
async def rescues(
    sprint: Sprint | None = Depends(active_sprint), user: User = Depends(current_user)
):
    if sprint is None:
        return []
    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    cal = engine.calendar_for(sprint)
    weights = engine.weights_for(sprint)
    users = await presenter.user_map(presenter.ids_in(stories))

    out = []
    for story in stories:
        if story.author_id == user.id:
            continue
        for review in story.reviews:
            if review.assignee_id == user.id:
                continue
            if review.status not in (ReviewStatus.ACTIVE, ReviewStatus.ESCALATED):
                continue
            payload = presenter.review_out(review, story, cal, weights, users)
            sla = payload["sla"] or {}
            if sla.get("breached") or review.status == ReviewStatus.ESCALATED:
                payload["story"] = presenter.story_out(story, cal, weights, users)
                out.append(payload)
    return out


@router.post("/{review_id}/reassign", dependencies=[Depends(require_admin)])
async def reassign(review_id: str, assignee_id: str):
    story, review, sprint = await load(review_id)
    target = await User.get(PydanticObjectId(assignee_id))
    if target is None:
        raise HTTPException(status_code=404, detail="No such user")
    if story.author_id == target.id:
        raise HTTPException(status_code=400, detail="The author cannot review their own PR")

    result = await engine.start_review(
        story, review, sprint, assignee_id=target.id, reason="Assigned by an admin"
    )
    await notifier.dispatch(result)
    return {"action": result.action, "assignee_id": assignee_id}


class FlagIn(BaseModel):
    message: str = Field(min_length=5, max_length=1000)
    reason: str = "other"


class ResolveIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/{review_id}/flag")
async def flag(review_id: str, body: FlagIn, user: User = Depends(current_user)):
    story, review, _ = await load(review_id)
    if review.assignee_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot flag your own review")
    try:
        result = await engine.flag_review(
            story, review.slot, user.id, body.message, body.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"action": result.action, "detail": result.detail}


@router.get("/flags/mine")
async def my_flags(user: User = Depends(current_user)):
    query = (
        {"flags": {"$exists": True, "$ne": []}}
        if user.is_admin
        else {
            "flags": {
                "$elemMatch": {
                    "$or": [{"raised_by": user.id}, {"against_user_id": user.id}]
                }
            }
        }
    )
    stories = await StoryDoc.find(query).to_list()
    users = await presenter.user_map(presenter.ids_in(stories))

    out = []
    for story in stories:
        for flag in presenter.flags_visible_to(story, user, users):
            out.append(
                {
                    **flag,
                    "story_id": str(story.id),
                    "jira_key": story.jira_key,
                    "summary": story.summary,
                }
            )
    out.sort(key=lambda f: f["created_at"], reverse=True)
    return out


@router.post("/{review_id}/flags/resolve", dependencies=[Depends(require_admin)])
async def resolve_flag(
    review_id: str, body: ResolveIn, admin: User = Depends(require_admin)
):
    story, review, _ = await load(review_id)
    closed = 0
    for flag in story.flags:
        if flag.slot == review.slot and not flag.resolved:
            flag.resolved = True
            flag.resolved_by = admin.id
            flag.resolution_note = (body.note or "").strip() or None
            closed += 1
    if closed:
        await story.save()
    return {"resolved": closed}


class EscalateIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/{review_id}/escalate", dependencies=[Depends(require_admin)])
async def escalate(
    review_id: str, body: EscalateIn, admin: User = Depends(require_admin)
):
    story, review, _ = await load(review_id)
    try:
        result = await engine.admin_escalate(story, review.slot, admin.id, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"action": result.action, "note": body.note}


@router.get("/escalated")
async def escalated_reviews(
    sprint: Sprint | None = Depends(active_sprint), user: User = Depends(current_user)
):
    if sprint is None:
        return []
    stories = await Story.find(
        Story.sprint_id == sprint.id,
        {"reviews.status": ReviewStatus.ESCALATED.value},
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
            payload["story"] = presenter.story_out(
                story, cal, weights, users, sprint=sprint, viewer=user
            )
            payload["escalated_by"] = presenter.brief(users.get(review.escalated_by))
            out.append(payload)
    return out