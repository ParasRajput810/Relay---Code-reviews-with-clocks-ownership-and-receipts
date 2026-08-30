"""The review lifecycle.

With reviews embedded in their story, every operation here loads one document,
mutates it, and saves it. There are no joins and no partial writes: a breach
that reassigns a review and records the handover either lands completely or
not at all.

    PR raised + implementation done -> slot 1 clock starts
    slot 1 completed                -> slot 2 clock starts, if the story has one
    window exhausted                -> weighted-random reassign, private notice
    out of hops                     -> admin escalation queue
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from beanie import PydanticObjectId

from app.models.entities import (
    Assignment,
    Event,
    EventType,
    Outcome,
    Review,
    ReviewStatus,
    ScoreEntry,
    Sprint,
    Story,
    User,
)
from app.services import assignment as picker
from app.services import scoring
from app.services import sla_clock as clock

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Result:
    story_id: PydanticObjectId
    slot: int
    action: str
    previous_assignee_id: PydanticObjectId | None = None
    new_assignee_id: PydanticObjectId | None = None
    points: int = 0
    detail: str = ""


# --------------------------------------------------------------------------
# Sprint context
# --------------------------------------------------------------------------
def calendar_for(sprint: Sprint | None) -> clock.WorkCalendar:
    if sprint is None:
        return clock.WorkCalendar.build()
    return clock.WorkCalendar.build(
        working_days=list(sprint.working_days or [0, 1, 2, 3, 4]),
        holidays=list(sprint.holidays or []),
        tz=sprint.timezone or "UTC",
    )


def weights_for(sprint: Sprint | None) -> scoring.ScoringWeights:
    return scoring.ScoringWeights.from_mapping(
        (sprint.scoring_weights if sprint else None) or None
    )


async def open_review_counts(user_ids: list[PydanticObjectId]) -> dict:
    """How many active reviews each person is holding, across all sprints."""
    if not user_ids:
        return {}
    pipeline = [
        {"$unwind": "$reviews"},
        {
            "$match": {
                "reviews.status": ReviewStatus.ACTIVE.value,
                "reviews.assignee_id": {"$in": user_ids},
            }
        },
        {"$group": {"_id": "$reviews.assignee_id", "n": {"$sum": 1}}},
    ]
    rows = await Story.aggregate(pipeline).to_list()
    return {row["_id"]: row["n"] for row in rows}


async def candidates_for(sprint: Sprint) -> list[picker.Candidate]:
    """Only people on this sprint's roster are eligible."""
    ids = sprint.member_ids()
    if not ids:
        return []
    users = await User.find({"_id": {"$in": ids}}).to_list()
    loads = await open_review_counts(ids)

    out = []
    for user in users:
        member = sprint.member(user.id)
        out.append(
            picker.Candidate(
                user_id=user.id,
                display_name=user.display_name,
                open_reviews=loads.get(user.id, 0),
                max_concurrent=user.max_concurrent_reviews,
                is_active=user.is_active and bool(member and member.is_active),
                # Someone on leave is skipped, so a review does not sit
                # breaching against a person who is on a beach.
                accepts_reviews=(
                    user.accepts_reviews
                    and not user.is_away
                    and bool(member and member.accepts_reviews)
                ),
            )
        )
    return out


# --------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------
async def record(
    *,
    type: EventType,
    message: str,
    sprint_id: PydanticObjectId | None = None,
    actor_id: PydanticObjectId | None = None,
    subject_user_id: PydanticObjectId | None = None,
    story_id: PydanticObjectId | None = None,
    slot: int | None = None,
    payload: dict | None = None,
    is_public: bool = True,
) -> None:
    await Event(
        type=type,
        message=message,
        sprint_id=sprint_id,
        actor_id=actor_id,
        subject_user_id=subject_user_id,
        story_id=story_id,
        slot=slot,
        payload=payload,
        is_public=is_public,
    ).insert()


# --------------------------------------------------------------------------
# Lifecycle
# --------------------------------------------------------------------------
async def start_review(
    story: Story,
    review: Review,
    sprint: Sprint | None,
    *,
    assignee_id: PydanticObjectId | None = None,
    now: datetime | None = None,
    reason: str = "Clock started",
    save: bool = True,
    exclude_ids: set | None = None,
) -> Result:
    """Put a review on the clock, choosing someone if it has nobody."""
    now = now or clock.utcnow()
    cal = calendar_for(sprint)

    if sprint:
        review.sla_hours = sprint.sla_hours

    if assignee_id is None and review.assignee_id is None:
        if sprint is None:
            return Result(story.id, review.slot, "blocked", detail="Story has no sprint")
        siblings = {
            r.assignee_id
            for r in story.reviews
            if r.slot != review.slot and r.assignee_id
        }
        siblings |= exclude_ids or set()
        decision = picker.select_reviewer(
            await candidates_for(sprint),
            picker.Context(
                author_id=story.author_id,
                previous_holder_ids=siblings,
                breached_holder_ids=set(),
                hop_count=review.hop_count,
                max_hops=sprint.max_hops,
            ),
        )
        if decision.escalate:
            return await escalate(story, review, decision.reason, save=save)
        assignee_id = decision.assignee_id
        reason = decision.reason

    review.assignee_id = assignee_id or review.assignee_id
    review.status = ReviewStatus.ACTIVE
    review.started_at = now
    review.deadline_at = clock.deadline_for(now, review.sla_hours, cal)
    review.assignments.append(
        Assignment(user_id=review.assignee_id, assigned_at=now, reason=reason)
    )

    if save:
        await story.save()

    await record(
        type=EventType.ASSIGNED,
        message=f"PR Review {review.slot} on {story.jira_key} is on the clock",
        sprint_id=story.sprint_id,
        subject_user_id=review.assignee_id,
        story_id=story.id,
        slot=review.slot,
        payload={"sla_hours": review.sla_hours},
    )
    return Result(
        story.id, review.slot, "started", new_assignee_id=review.assignee_id, detail=reason
    )


async def begin_cycle(
    story: Story, sprint: Sprint | None, now: datetime | None = None
) -> list[Result]:
    now = now or clock.utcnow()

    if not story.has_pr:
        return []
    if not (story.ready_for_review or story.implementation_done_at):
        return []

    pending = [r for r in story.reviews if r.status == ReviewStatus.PENDING]
    if not pending:
        return []

    results: list[Result] = []
    taken: set = set()

    for review in sorted(pending, key=lambda r: r.slot):
        result = await start_review(
            story,
            review,
            sprint,
            now=now,
            reason="Story marked ready for review",
            exclude_ids=taken,
            save=False,
        )
        if result.new_assignee_id:
            taken.add(result.new_assignee_id)
        results.append(result)

    await story.save()
    for result in results:
        await _notify_started(story, result)
    return results


async def _notify_started(story: Story, result: Result) -> None:
    if result.action == "started" and result.new_assignee_id:
        from app.services import notifier

        await notifier.dispatch(result)


async def complete_review(
    story: Story,
    review: Review,
    sprint: Sprint | None,
    *,
    now: datetime | None = None,
    comments_left: int | None = None,
    change_requests: int | None = None,
) -> Result:
    """Score the review, close it, and advance to the next slot if any."""
    now = now or clock.utcnow()
    cal = calendar_for(sprint)

    if comments_left is not None:
        review.comments_left = comments_left
    if change_requests is not None:
        review.change_requests = change_requests

    review.completed_at = now
    review.status = ReviewStatus.COMPLETED

    started = review.started_at or now
    elapsed = clock.working_seconds_between(started, now, cal)
    breached = elapsed >= review.sla_hours * 3600

    receipt = scoring.score_review(
        scoring.ReviewFacts(
            sla_hours=review.sla_hours,
            elapsed_seconds=elapsed,
            breached=breached,
            slot=review.slot,
            lines_changed=story.lines_changed,
            files_changed=story.files_changed,
            comments_left=review.comments_left,
            change_requests=review.change_requests,
            was_rescue=review.was_rescue,
        ),
        weights_for(sprint),
    )
    review.points_awarded = receipt.total
    review.score_receipt = receipt.as_dict()

    if (open_row := review.open_assignment) is not None:
        open_row.released_at = now
        open_row.outcome = Outcome.COMPLETED
        open_row.sla_seconds_held = clock.working_seconds_between(
            open_row.assigned_at, now, cal
        )

    # Reviews are independent now, so completing one does not start another —
    # they all started together when the story became ready.
    await story.save()

    if review.assignee_id:
        await ScoreEntry(
            user_id=review.assignee_id,
            sprint_id=story.sprint_id,
            story_id=story.id,
            slot=review.slot,
            points=receipt.total,
            receipt=receipt.as_dict(),
            note=f"PR Review {review.slot} on {story.jira_key}",
        ).insert()

    await record(
        type=EventType.COMPLETED,
        message=f"PR Review {review.slot} on {story.jira_key} landed",
        sprint_id=story.sprint_id,
        subject_user_id=review.assignee_id,
        story_id=story.id,
        slot=review.slot,
        payload={"points": receipt.total},
    )

    return Result(
        story.id,
        review.slot,
        "completed",
        previous_assignee_id=review.assignee_id,
        points=receipt.total,
        detail="Review complete",
    )


async def escalate(
    story: Story, review: Review, reason: str, save: bool = True
) -> Result:
    review.status = ReviewStatus.ESCALATED
    if save:
        await story.save()
    await record(
        type=EventType.ESCALATED,
        message=f"PR Review {review.slot} on {story.jira_key} needs a decision",
        sprint_id=story.sprint_id,
        story_id=story.id,
        slot=review.slot,
        payload={"reason": reason},
        is_public=False,
    )
    return Result(story.id, review.slot, "escalated", detail=reason)


async def handle_breach(
    story: Story, review: Review, sprint: Sprint | None, now: datetime | None = None
) -> Result:
    """The window closed. Move it on, or escalate if out of hops."""
    now = now or clock.utcnow()
    cal = calendar_for(sprint)
    previous = review.assignee_id
    review.breach_count += 1

    if (open_row := review.open_assignment) is not None:
        open_row.released_at = now
        open_row.outcome = Outcome.BREACHED
        open_row.sla_seconds_held = clock.working_seconds_between(
            open_row.assigned_at, now, cal
        )

    if sprint is None:
        return await escalate(story, review, "Story has no sprint")

    decision = picker.select_reviewer(
        await candidates_for(sprint),
        picker.Context(
            author_id=story.author_id,
            previous_holder_ids=review.held_by,
            breached_holder_ids=review.breached_by,
            hop_count=review.hop_count,
            max_hops=sprint.max_hops,
        ),
    )

    # Breaches are recorded privately. Public surfaces celebrate only.
    await record(
        type=EventType.BREACHED,
        message=f"PR Review {review.slot} on {story.jira_key} passed its window",
        sprint_id=story.sprint_id,
        subject_user_id=previous,
        story_id=story.id,
        slot=review.slot,
        is_public=False,
    )

    if decision.escalate:
        result = await escalate(story, review, decision.reason)
        result.previous_assignee_id = previous
        return result

    review.hop_count += 1
    review.assignee_id = decision.assignee_id
    review.started_at = now
    review.deadline_at = clock.deadline_for(now, review.sla_hours, cal)
    review.status = ReviewStatus.ACTIVE
    review.assignments.append(
        Assignment(
            user_id=decision.assignee_id, assigned_at=now, reason=decision.reason
        )
    )
    await story.save()

    await record(
        type=EventType.REASSIGNED,
        message=f"PR Review {review.slot} on {story.jira_key} moved to a new reviewer",
        sprint_id=story.sprint_id,
        subject_user_id=decision.assignee_id,
        story_id=story.id,
        slot=review.slot,
        payload={"hop": review.hop_count},
        is_public=False,
    )
    return Result(
        story.id,
        review.slot,
        "reassigned",
        previous_assignee_id=previous,
        new_assignee_id=decision.assignee_id,
        detail=decision.reason,
    )


async def rescue(
    story: Story,
    review: Review,
    sprint: Sprint | None,
    user_id: PydanticObjectId,
    now: datetime | None = None,
) -> Result:
    """Someone volunteers for a stalled review.

    The counterweight to the breach mechanic: somebody has to clear the
    backlog, and the board should notice who does.
    """
    now = now or clock.utcnow()
    if story.author_id == user_id:
        raise ValueError("You cannot review your own pull request")

    if (open_row := review.open_assignment) is not None:
        open_row.released_at = now
        open_row.outcome = Outcome.HANDED_OVER

    review.assignee_id = user_id
    review.was_rescue = True
    review.status = ReviewStatus.ACTIVE
    review.started_at = now
    review.deadline_at = clock.deadline_for(now, review.sla_hours, calendar_for(sprint))
    review.assignments.append(
        Assignment(
            user_id=user_id,
            assigned_at=now,
            reason="Volunteered to rescue a stalled review",
        )
    )
    await story.save()

    await record(
        type=EventType.RESCUED,
        message=f"PR Review {review.slot} on {story.jira_key} was picked up",
        sprint_id=story.sprint_id,
        actor_id=user_id,
        subject_user_id=user_id,
        story_id=story.id,
        slot=review.slot,
    )
    return Result(story.id, review.slot, "rescued", new_assignee_id=user_id)


# --------------------------------------------------------------------------
# Sweep
# --------------------------------------------------------------------------
async def sweep() -> list[Result]:
    """Act on every clock that has run out.

    A paused clock cannot breach - the check below is what makes excluding
    weekends actually true rather than merely intended.
    """
    now = clock.utcnow()
    results: list[Result] = []

    sprints = {s.id: s for s in await Sprint.find_all().to_list()}
    stories = await Story.find({"reviews.status": ReviewStatus.ACTIVE.value}).to_list()

    for story in stories:
        sprint = sprints.get(story.sprint_id)

        # An admin has frozen this sprint deliberately - a release freeze, an
        # outage, an offsite. Nothing breaches until they lift it.
        if sprint is not None and sprint.is_paused:
            continue

        cal = calendar_for(sprint)
        if not cal.is_working_moment(now):
            continue
        for review in story.reviews:
            if review.status != ReviewStatus.ACTIVE or not review.started_at:
                continue
            elapsed = clock.working_seconds_between(review.started_at, now, cal)
            if elapsed >= review.sla_hours * 3600:
                results.append(await handle_breach(story, review, sprint, now=now))

    return results


# --------------------------------------------------------------------------
# Flags and escalation
# --------------------------------------------------------------------------
async def flag_review(
    story: Story,
    slot: int,
    raised_by: PydanticObjectId,
    message: str,
    reason: str = "other",
) -> Result:
    """Raise a concern about a completed review.

    Deliberately private: the flag reaches admins and the reviewer it names,
    and appears nowhere else. Public flagging would turn the board into a
    place where people get called out, which would kill participation faster
    than any missed SLA.
    """
    from app.models.entities import FlagReason, ReviewFlag

    review = story.review(slot)
    if review is None:
        raise ValueError(f"This story has no PR Review {slot}")
    if not message.strip():
        raise ValueError("A flag needs a message explaining the concern")

    try:
        parsed = FlagReason(reason)
    except ValueError:
        parsed = FlagReason.OTHER

    story.flags.append(
        ReviewFlag(
            raised_by=raised_by,
            against_user_id=review.assignee_id,
            slot=slot,
            reason=parsed,
            message=message.strip(),
        )
    )
    await story.save()

    await record(
        type=EventType.REVIEW_FLAGGED,
        message=f"PR Review {slot} on {story.jira_key} was flagged",
        sprint_id=story.sprint_id,
        actor_id=raised_by,
        subject_user_id=review.assignee_id,
        story_id=story.id,
        slot=slot,
        is_public=False,  # admins and the named reviewer only
    )
    return Result(story.id, slot, "flagged", detail=message.strip()[:120])


async def admin_escalate(
    story: Story, slot: int, admin_id: PydanticObjectId, note: str
) -> Result:
    """An admin parks a review for a human decision.

    Unlike the automatic out-of-hops escalation, this one is visible to the
    whole team: everyone should be able to see why a story stopped moving.
    """
    review = story.review(slot)
    if review is None:
        raise ValueError(f"This story has no PR Review {slot}")

    review.status = ReviewStatus.ESCALATED
    review.escalated_by = admin_id
    review.escalation_note = note.strip() or None
    review.escalated_at = clock.utcnow()

    if (open_row := review.open_assignment) is not None:
        open_row.released_at = review.escalated_at
        open_row.outcome = Outcome.HANDED_OVER
        open_row.reason = "Escalated by an admin"

    await story.save()

    await record(
        type=EventType.ESCALATED,
        message=f"PR Review {slot} on {story.jira_key} was escalated",
        sprint_id=story.sprint_id,
        actor_id=admin_id,
        story_id=story.id,
        slot=slot,
        payload={"note": review.escalation_note},
        is_public=True,
    )
    return Result(story.id, slot, "escalated", detail=note)


async def reassign_away_members(now: datetime | None = None) -> list[Result]:
    """Hand on reviews held by people who are now away.

    Without this, marking yourself on leave does nothing for work already on
    your plate - it just breaches while you are gone and lands on someone
    else anyway, with a penalty attached to your name.
    """
    now = now or clock.utcnow()
    away = [u async for u in User.find(User.away_until != None) if u.is_away]  # noqa: E711
    if not away:
        return []

    away_ids = {u.id for u in away}
    sprints = {s.id: s for s in await Sprint.find_all().to_list()}
    results: list[Result] = []

    stories = await Story.find(
        {"reviews": {"$elemMatch": {"status": ReviewStatus.ACTIVE.value,
                                    "assignee_id": {"$in": list(away_ids)}}}}
    ).to_list()

    for story in stories:
        sprint = sprints.get(story.sprint_id)
        if sprint is None or sprint.is_paused:
            continue
        for review in story.reviews:
            if review.status != ReviewStatus.ACTIVE:
                continue
            if review.assignee_id not in away_ids:
                continue

            previous = review.assignee_id
            if (open_row := review.open_assignment) is not None:
                open_row.released_at = now
                open_row.outcome = Outcome.HANDED_OVER
                open_row.reason = "Reviewer is away"

            decision = picker.select_reviewer(
                await candidates_for(sprint),
                picker.Context(
                    author_id=story.author_id,
                    previous_holder_ids=review.held_by,
                    breached_holder_ids=review.breached_by,
                    hop_count=review.hop_count,
                    max_hops=sprint.max_hops,
                ),
            )
            if decision.escalate:
                results.append(await escalate(story, review, decision.reason))
                continue

            # The clock restarts: the new reviewer inherits the task, not the
            # time already burned by someone who was on leave.
            review.assignee_id = decision.assignee_id
            review.started_at = now
            review.deadline_at = clock.deadline_for(
                now, review.sla_hours, calendar_for(sprint)
            )
            review.assignments.append(
                Assignment(
                    user_id=decision.assignee_id,
                    assigned_at=now,
                    reason="Previous reviewer is away",
                )
            )
            await story.save()

            await record(
                type=EventType.REASSIGNED,
                message=f"PR Review {review.slot} on {story.jira_key} moved - reviewer away",
                sprint_id=sprint.id,
                subject_user_id=decision.assignee_id,
                story_id=story.id,
                slot=review.slot,
                is_public=False,
            )
            results.append(
                Result(
                    story.id,
                    review.slot,
                    "reassigned",
                    previous_assignee_id=previous,
                    new_assignee_id=decision.assignee_id,
                    detail="Previous reviewer is away",
                )
            )
    return results