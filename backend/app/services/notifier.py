"""Engine results to Teams messages."""
from __future__ import annotations

import logging

from app.core.config import settings
from app.integrations import teams
from app.models.entities import Sprint, Story, User
from app.services.review_engine import Result

log = logging.getLogger(__name__)


def story_url(story_id) -> str:
    return f"{settings.PUBLIC_URL}/stories/{story_id}"


async def _private(user: User | None, message: teams.Message) -> None:
    await teams.send_direct(getattr(user, "teams_webhook", None), message)


async def _sprint_webhook(sprint_id) -> str | None:
    if sprint_id is None:
        return None
    from app.core.security import decrypt

    sprint = await Sprint.get(sprint_id)
    if sprint is None or not sprint.teams_webhook:
        return None
    return decrypt(sprint.teams_webhook)


async def test_webhook(raw_url: str) -> tuple[bool, str | None]:
    """Send a test card to a raw (unencrypted) webhook. Used by the admin UI."""
    return await teams.send_to(raw_url, teams.test_ping(settings.PUBLIC_URL))


async def dispatch(result: Result) -> None:
    story = await Story.get(result.story_id)
    if story is None:
        return
    review = story.review(result.slot)
    if review is None:
        return

    url = story_url(story.id)
    due = review.deadline_at.strftime("%a %d %b, %H:%M") if review.deadline_at else "soon"
    webhook = await _sprint_webhook(story.sprint_id)

    if result.action == "breach_notify":
        # SLA breached: ask the channel to reassign. No auto-assignment.
        reviewer = await User.get(result.previous_assignee_id) if result.previous_assignee_id else None
        reviewer_name = reviewer.display_name if reviewer else "the current reviewer"
        if webhook:
            await teams.send_channel(
                teams.sla_breach_reassign(story.jira_key, review.slot, reviewer_name, url),
                webhook=webhook,
            )
        else:
            log.info(
                "[breach] %s PR Review %s breached but no sprint webhook configured",
                story.jira_key, review.slot,
            )

    elif result.action == "reassigned":
        new_reviewer = await User.get(result.new_assignee_id) if result.new_assignee_id else None
        previous = await User.get(result.previous_assignee_id) if result.previous_assignee_id else None
        author = await User.get(story.author_id) if story.author_id else None
        name = new_reviewer.display_name if new_reviewer else "another reviewer"
        if previous:
            await _private(previous, teams.breach_notice_to_reviewer(story.jira_key, review.slot, name, url))
        if author and (previous is None or author.id != previous.id):
            await _private(author, teams.breach_notice_to_author(story.jira_key, review.slot, name, url))
        if new_reviewer:
            await _private(new_reviewer, teams.new_assignment(story.jira_key, review.slot, due, 0, url))

    elif result.action == "started" and result.new_assignee_id:
        assignee = await User.get(result.new_assignee_id)
        await _private(assignee, teams.new_assignment(story.jira_key, review.slot, due, 0, url))
        if webhook:
            await teams.send_channel(
                teams.new_assignment(story.jira_key, review.slot, due, 0, url),
                webhook=webhook,
            )

    elif result.action == "escalated":
        await _private(None, teams.escalated(story.jira_key, review.slot, url))

    elif result.action == "rescued" and result.new_assignee_id:
        rescuer = await User.get(result.new_assignee_id)
        if rescuer:
            await teams.send_channel(
                teams.rescue_shoutout(rescuer.display_name, story.jira_key, url),
                webhook=webhook,
            )


async def announce_champion(sprint_name: str, user: User, points: int) -> None:
    await teams.send_channel(
        teams.sprint_champion(sprint_name, user.display_name, points, f"{settings.PUBLIC_URL}/recap"),
        webhook=None,
    )