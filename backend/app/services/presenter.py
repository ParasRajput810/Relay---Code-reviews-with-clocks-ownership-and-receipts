"""ORM documents to API shapes.

All SLA maths happens here, server-side. The browser renders a snapshot and
ticks a local copy between polls, but never decides state - in a system where
minutes decide points, a skewed laptop clock must not be able to disagree
with the server about who was late.
"""

from __future__ import annotations

from datetime import datetime

from beanie import PydanticObjectId

from app.models.entities import Outcome, Review, ReviewStatus, Sprint, Story, User
from app.services import scoring
from app.services import sla_clock as clock


def oid(value) -> str | None:
    return str(value) if value else None


def brief(user: User | None) -> dict | None:
    if user is None:
        return None
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "avatar_url": user.avatar_url,
    }


def sla_of(review: Review, cal: clock.WorkCalendar, now: datetime | None = None) -> dict | None:
    if not review.started_at:
        return None
    snap = clock.evaluate(
        review.started_at,
        review.sla_hours,
        cal,
        now=now,
        completed_at=review.completed_at,
        rescued=review.was_rescue and review.status == ReviewStatus.ACTIVE,
    )
    data = snap.as_dict()
    data["display"] = clock.format_remaining(snap.remaining_seconds)
    return data


def waiting_reason(review: Review, story: Story) -> str | None:
    if review.status != ReviewStatus.PENDING:
        return None

    earlier = [r for r in story.reviews if r.slot < review.slot]
    unfinished = [r for r in earlier if r.status != ReviewStatus.COMPLETED]
    if unfinished:
        first = min(unfinished, key=lambda r: r.slot)
        return f"Starts when PR Review {first.slot} lands"

    if not story.has_pr:
        return (
            "Waiting for a pull request. Relay matches them by the Jira key in "
            "the branch name or title."
        )
    if not story.implementation_done_at:
        return "Waiting for the Implementation sub-task to be marked done"
    return "Waiting to start"


def review_out(
    review: Review,
    story: Story,
    cal: clock.WorkCalendar,
    weights: scoring.ScoringWeights,
    users: dict,
    now: datetime | None = None,
) -> dict:
    return {
        "id": f"{story.id}:{review.slot}",
        "story_id": str(story.id),
        "slot": review.slot,
        "status": str(review.status),
        "sla_hours": review.sla_hours,
        "hop_count": review.hop_count,
        "breach_count": review.breach_count,
        "was_rescue": review.was_rescue,
        "assignee": brief(users.get(review.assignee_id)),
        "started_at": review.started_at,
        "deadline_at": review.deadline_at,
        "completed_at": review.completed_at,
        "points_awarded": review.points_awarded,
        "potential_points": scoring.potential_points(
            review.sla_hours,
            review.slot,
            story.lines_changed,
            story.files_changed,
            weights,
        ),
        "jira_subtask_key": review.jira_subtask_key,
        "sla": sla_of(review, cal, now),
        "receipt": review.score_receipt,
        "escalation_note": review.escalation_note,
        "escalated_at": review.escalated_at,
        "waiting_reason": waiting_reason(review, story),
    }


def jira_issue_url(story: Story, sprint: Sprint | None) -> str | None:
    """Link to the issue on the team's own Jira site.

    The site URL is captured at import time. Guessing at a hostname produces
    links that 404, which is worse than showing no link at all.
    """
    base = (sprint.site_url if sprint else None) or ""
    if not base:
        return None
    return f"{base.rstrip('/')}/browse/{story.jira_key}"


def flags_visible_to(story: Story, viewer, users: dict) -> list[dict]:
    """Flags this viewer is allowed to see.

    Admins see all of them. Everyone else sees only flags they raised or that
    name them. A flag is feedback between two people and an admin, never a
    public record.
    """
    out = []
    for flag in story.flags:
        allowed = (
            viewer is not None
            and (
                viewer.is_admin
                or flag.raised_by == viewer.id
                or flag.against_user_id == viewer.id
            )
        )
        if not allowed:
            continue
        out.append(
            {
                "raised_by": brief(users.get(flag.raised_by)),
                "against": brief(users.get(flag.against_user_id)),
                "slot": flag.slot,
                "reason": str(flag.reason),
                "message": flag.message,
                "created_at": flag.created_at,
                "resolved": flag.resolved,
                "resolution_note": flag.resolution_note,
            }
        )
    return out


def story_out(
    story: Story,
    cal: clock.WorkCalendar,
    weights: scoring.ScoringWeights,
    users: dict,
    now: datetime | None = None,
    sprint: Sprint | None = None,
    viewer=None,
) -> dict:
    reviews = [review_out(r, story, cal, weights, users, now) for r in story.reviews]
    blocked = any(
        r["status"] in ("active", "escalated")
        and r["sla"]
        and (r["sla"]["breached"] or r["sla"]["percent_remaining"] < 0.15)
        for r in reviews
    )
    return {
        "id": str(story.id),
        "jira_key": story.jira_key,
        "summary": story.summary,
        "author": brief(users.get(story.author_id)),
        "pr_url": (story.primary_pr.url if story.primary_pr else None),
        "pr_title": (story.primary_pr.title if story.primary_pr else None),
        "prs": [
            {
                "id": pr.id,
                "repo": pr.repo,
                "url": pr.url,
                "title": pr.title,
                "lines_changed": pr.lines_changed,
                "files_changed": pr.files_changed,
                "state": pr.state,
            }
            for pr in story.prs
        ],
        "repo_count": len({pr.repo for pr in story.prs if pr.repo}),
        "lines_changed": story.lines_changed,
        "files_changed": story.files_changed,
        "review_count": story.review_count,
        "blocked_on_review": blocked,
        "jira_url": jira_issue_url(story, sprint),
        "added_manually": story.added_manually,
        "flag_count": len([f for f in story.flags if not f.resolved]),
        "flags": flags_visible_to(story, viewer, users),
        "reviews": reviews,
    }


def timeline_of(story: Story, users: dict) -> list[dict]:
    """What happened, in order. Makes a reassignment legible rather than
    mysterious: who held it, for how long, and why it moved."""
    entries: list[dict] = []

    if story.implementation_done_at:
        entries.append(
            {
                "at": story.implementation_done_at,
                "kind": "implementation_done",
                "title": "Implementation done",
                "detail": (
                    f"{len(story.prs)} pull requests raised"
                    if len(story.prs) > 1
                    else (story.primary_pr.title if story.primary_pr else "Pull request raised")
                ),
            }
        )

    labels = {
        Outcome.BREACHED: ("breached", "Window closed"),
        Outcome.COMPLETED: ("completed", "Review completed"),
        Outcome.HANDED_OVER: ("handed_over", "Handed over"),
    }

    for review in sorted(story.reviews, key=lambda r: r.slot):
        for a in review.assignments:
            entries.append(
                {
                    "at": a.assigned_at,
                    "kind": "assigned",
                    "title": f"PR Review {review.slot} assigned",
                    "detail": a.reason or "",
                    "user": brief(users.get(a.user_id)),
                    "slot": review.slot,
                }
            )
            if a.released_at and a.outcome != Outcome.OPEN:
                kind, title = labels.get(a.outcome, ("event", str(a.outcome)))
                entries.append(
                    {
                        "at": a.released_at,
                        "kind": kind,
                        "title": f"{title} - PR Review {review.slot}",
                        "detail": f"Held for {clock.format_remaining(a.sla_seconds_held)} of SLA time",
                        "user": brief(users.get(a.user_id)),
                        "slot": review.slot,
                    }
                )

    entries.sort(key=lambda e: e["at"])
    return entries


def sprint_out(sprint: Sprint) -> dict:
    return {
        "id": str(sprint.id),
        "name": sprint.name,
        "state": str(sprint.state),
        "goal": sprint.goal,
        "starts_at": sprint.starts_at,
        "ends_at": sprint.ends_at,
        "sla_hours": sprint.sla_hours,
        "max_hops": sprint.max_hops,
        "working_days": list(sprint.working_days or []),
        "timezone": sprint.timezone,
        "member_count": len(sprint.members),
        "is_paused": sprint.is_paused,
        "pause_reason": sprint.pause_reason,
        "paused_at": sprint.paused_at,
        "site_url": sprint.site_url,
        "jira_sprint_id": sprint.jira_sprint_id,
        "jira_board_id": sprint.jira_board_id,
    }


async def user_map(*id_groups) -> dict:
    """Fetch every user referenced by a page in one query."""
    ids: set[PydanticObjectId] = set()
    for group in id_groups:
        ids.update(i for i in group if i)
    if not ids:
        return {}
    users = await User.find({"_id": {"$in": list(ids)}}).to_list()
    return {u.id: u for u in users}


def ids_in(stories: list[Story]) -> list:
    out = []
    for story in stories:
        out.append(story.author_id)
        for review in story.reviews:
            out.append(review.assignee_id)
            out.extend(a.user_id for a in review.assignments)
    return out