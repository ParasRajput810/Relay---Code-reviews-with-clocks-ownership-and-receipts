from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.deps import active_sprint, current_user, require_admin
from app.models.entities import ReviewStatus, Sprint, SprintState, Story, User
from app.models.entities import Story as StoryDoc
from app.services import assignment as picker
from app.services import notifier, presenter, readiness, recap, writeback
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
    open_states = [
        ReviewStatus.ACTIVE.value,
        ReviewStatus.ESCALATED.value,
        ReviewStatus.PENDING.value,
    ]
    stories = await Story.find(
        {
            "reviews": {
                "$elemMatch": {"assignee_id": user.id, "status": {"$in": open_states}}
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
            if review.status not in (
                ReviewStatus.ACTIVE,
                ReviewStatus.ESCALATED,
                ReviewStatus.PENDING,
            ):
                continue
            payload = presenter.review_out(review, story, cal, weights, users)
            payload["story"] = presenter.story_out(
                story, cal, weights, users, sprint=sprint, viewer=user
            )
            out.append(payload)

    out.sort(
        key=lambda r: (
            r["status"] == "pending",
            (r["sla"] or {}).get("remaining_seconds", 10**9),
            r["story"]["jira_key"],
        )
    )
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
@router.get("/my-stories")
async def my_stories(user: User = Depends(current_user)):
    stories = await Story.find(
        Story.author_id == user.id,
        {
            "reviews.status": {
                "$in": [
                    ReviewStatus.PENDING.value,
                    ReviewStatus.ACTIVE.value,
                    ReviewStatus.ESCALATED.value,
                ]
            }
        },
    ).to_list()

    sprints = {s.id: s for s in await Sprint.find_all().to_list()}
    users = await presenter.user_map(presenter.ids_in(stories))

    out = []
    for story in stories:
        sprint = sprints.get(story.sprint_id)
        cal = engine.calendar_for(sprint)
        weights = engine.weights_for(sprint)

        payload = presenter.story_out(
            story, cal, weights, users, sprint=sprint, viewer=user
        )

        blocking = None
        for review in sorted(story.reviews, key=lambda r: r.slot):
            if review.status in (ReviewStatus.ACTIVE, ReviewStatus.ESCALATED):
                blocking = review
                break
        if blocking is None:
            blocking = next(
                (r for r in sorted(story.reviews, key=lambda r: r.slot)
                 if r.status == ReviewStatus.PENDING),
                None,
            )

        if blocking is not None:
            sla = presenter.sla_of(blocking, cal)
            payload["blocking_review"] = {
                "id": f"{story.id}:{blocking.slot}",
                "slot": blocking.slot,
                "status": str(blocking.status),
                "reviewer": presenter.brief(users.get(blocking.assignee_id)),
                "sla": sla,
                "waiting_reason": presenter.waiting_reason(blocking, story),
                "breached": bool(sla and sla["breached"]),
                "hop_count": blocking.hop_count,
                "breach_count": blocking.breach_count,
                "can_reassign": bool(
                    (sla and sla["breached"])
                    or blocking.status == ReviewStatus.ESCALATED
                ),
            }
        out.append(payload)

    # Most overdue first — that is the one costing the author time.
    out.sort(
        key=lambda s: (
            (s.get("blocking_review") or {}).get("sla") or {}
        ).get("remaining_seconds", 10**9)
    )
    return out

class HandoverIn(BaseModel):
    assignee_id: str | None = None
    reason: str = Field(default="", max_length=280)


@router.post("/{review_id}/handover")
async def handover(
    review_id: str, body: HandoverIn, user: User = Depends(current_user)
):
    story, review, sprint = await load(review_id)

    is_author = story.author_id == user.id
    if not (is_author or user.is_admin):
        raise HTTPException(
            status_code=403,
            detail="Only the person who raised the story, or an admin, can reassign it",
        )

    cal = engine.calendar_for(sprint)
    sla = presenter.sla_of(review, cal)
    breached = bool(sla and sla["breached"]) or review.status == ReviewStatus.ESCALATED

    if is_author and not user.is_admin and not breached:
        remaining = (sla or {}).get("display", "the window")
        raise HTTPException(
            status_code=409,
            detail=(
                f"This review still has {remaining} left. It can be reassigned "
                "once the window closes — Relay will also do it automatically."
            ),
        )

    previous = await User.get(review.assignee_id) if review.assignee_id else None

    if body.assignee_id:
        target = await User.get(PydanticObjectId(body.assignee_id))
        if target is None:
            raise HTTPException(status_code=404, detail="No such user")
        if target.id == story.author_id:
            raise HTTPException(
                status_code=400, detail="The author cannot review their own pull request"
            )
        if target.id in review.breached_by:
            raise HTTPException(
                status_code=400,
                detail=f"{target.display_name} already let this review lapse",
            )
        if sprint and sprint.member(target.id) is None:
            raise HTTPException(
                status_code=400, detail=f"{target.display_name} is not on this sprint"
            )
    else:
        if sprint is None:
            raise HTTPException(status_code=409, detail="This story has no sprint")
        decision = picker.select_reviewer(
            await engine.candidates_for(sprint),
            picker.Context(
                author_id=story.author_id,
                previous_holder_ids=review.held_by,
                breached_holder_ids=review.breached_by,
                hop_count=0,  # a person chose this, so hop limits do not apply
                max_hops=99,
            ),
        )
        if decision.escalate or not decision.assignee_id:
            raise HTTPException(
                status_code=409,
                detail=f"Nobody eligible is free right now. {decision.reason}",
            )
        target = await User.get(decision.assignee_id)

    reason = body.reason.strip() or (
        "Reassigned by the story author after the review window closed."
        if is_author
        else "Reassigned by an admin."
    )

    result = await engine.start_review(
        story, review, sprint, assignee_id=target.id, reason=reason
    )
    story = await Story.get(story.id)
    review = story.review(review.slot)

    mirrored = await writeback.mirror_reassignment(
        acting_user=user,
        story=story,
        review=review,
        new_reviewer=target,
        previous_reviewer=previous,
        reason=reason,
    )

    await notifier.dispatch(result)
    return {
        "action": "reassigned",
        "from": previous.display_name if previous else None,
        "to": target.display_name,
        "reason": reason,
        "writeback": mirrored.as_dict(),
    }


@router.get("/{review_id}/handover/candidates")
async def handover_candidates(review_id: str, user: User = Depends(current_user)):
    story, review, sprint = await load(review_id)
    if story.author_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="Not your story")
    if sprint is None:
        return []

    candidates = await engine.candidates_for(sprint)
    users = {u.id: u for u in await User.find({"_id": {"$in": sprint.member_ids()}}).to_list()}

    out = []
    for c in candidates:
        blocked = None
        if c.user_id == story.author_id:
            blocked = "raised this story"
        elif c.user_id in review.breached_by:
            blocked = "already let this review lapse"
        elif c.user_id == review.assignee_id:
            blocked = "already has it"
        elif not c.accepts_reviews:
            blocked = "not taking reviews"

        out.append(
            {
                "id": str(c.user_id),
                "display_name": c.display_name,
                "avatar_url": getattr(users.get(c.user_id), "avatar_url", None),
                "open_reviews": c.open_reviews,
                "max_concurrent": c.max_concurrent,
                "eligible": blocked is None,
                "blocked_because": blocked,
            }
        )
    # Least loaded first — the useful default.
    out.sort(key=lambda p: (not p["eligible"], p["open_reviews"]))
    return out

@router.get("/my-work")
async def my_work(user: User = Depends(current_user)):
    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    if sprint is None:
        return {"needs_pr": [], "in_progress": [], "sprint": None}

    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    users = await presenter.user_map(presenter.ids_in(stories))
    cal = engine.calendar_for(sprint)
    weights = engine.weights_for(sprint)

    needs_pr, in_progress = [], []

    for story in stories:
        my_tasks = [
            t for t in story.subtasks if t.kind == "work" and t.assignee_id == user.id
        ]
        if story.author_id != user.id and not my_tasks:
            continue

        if story.reviews and all(
            r.status == ReviewStatus.COMPLETED for r in story.reviews
        ):
            continue

        owes, why = readiness.needs_pull_request(
            subtasks=[
                {"summary": t.summary, "done": t.done, "key": t.key}
                for t in story.subtasks
            ],
            has_pr=story.has_pr,
            story_status=story.jira_status,
        )

        payload = presenter.story_out(
            story, cal, weights, users, sprint=sprint, viewer=user
        )
        payload["reason"] = why
        payload["jira_status"] = story.jira_status
        payload["my_tasks"] = [
            {"key": t.key, "summary": t.summary, "done": t.done, "status": t.status}
            for t in my_tasks
        ]
        payload["outstanding_work"] = [
            {"key": t.key, "summary": t.summary, "status": t.status}
            for t in story.outstanding_work
        ]

        if owes:
            needs_pr.append(payload)
        elif story.outstanding_work:
            in_progress.append(payload)

    return {
        "sprint": presenter.sprint_out(sprint),
        "needs_pr": needs_pr,
        "in_progress": in_progress,
    }


@router.get("/readiness")
async def readiness_report(user: User = Depends(current_user)):
    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    if sprint is None:
        return {"sprint": None, "stories": []}

    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    out = []
    for story in stories:
        verdict = readiness.assess(
            subtasks=[
                {"summary": t.summary, "done": t.done, "key": t.key}
                for t in story.subtasks
            ],
            story_status=story.jira_status,
            has_pr=story.has_pr,
        )
        out.append(
            {
                "id": str(story.id),
                "jira_key": story.jira_key,
                "summary": story.summary,
                "jira_status": story.jira_status,
                "has_pr": story.has_pr,
                "review_count": len(story.reviews),
                "review_states": [str(r.status) for r in story.reviews],
                "subtasks": [
                    {"summary": t.summary, "kind": t.kind, "done": t.done}
                    for t in story.subtasks
                ],
                **verdict.as_dict(),
            }
        )

    ready = sum(1 for s in out if s["ready"])
    out.sort(key=lambda s: (s["ready"], s["jira_key"]))
    return {
        "sprint": presenter.sprint_out(sprint),
        "summary": {
            "total": len(out),
            "ready_for_review": ready,
            "not_ready": len(out) - ready,
        },
        "stories": out,
    }