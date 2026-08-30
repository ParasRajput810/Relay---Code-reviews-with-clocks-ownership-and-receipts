"""Engine results to Teams messages.

One function decides who hears about a breach, and it addresses exactly two
people. Keeping that in a single place is what makes the tone rule auditable
rather than a note in a style guide.
"""

from __future__ import annotations

import logging

from app.core.config import settings
from app.integrations import teams
from app.models.entities import Story, User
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
    from app.models.entities import Sprint

    sprint = await Sprint.get(sprint_id)
    if sprint is None or not sprint.teams_webhook:
        return None
    return decrypt(sprint.teams_webhook)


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

    if result.action == "reassigned":
        new_reviewer = await User.get(result.new_assignee_id) if result.new_assignee_id else None
        previous = await User.get(result.previous_assignee_id) if result.previous_assignee_id else None
        author = await User.get(story.author_id) if story.author_id else None
        name = new_reviewer.display_name if new_reviewer else "another reviewer"

        # Both notices are private. Nothing about a missed window is public.
        if previous:
            await _private(
                previous, teams.breach_notice_to_reviewer(story.jira_key, review.slot, name, url)
            )
        if author and (previous is None or author.id != previous.id):
            await _private(
                author, teams.breach_notice_to_author(story.jira_key, review.slot, name, url)
            )
        if new_reviewer:
            await _private(
                new_reviewer,
                teams.new_assignment(story.jira_key, review.slot, due, 0, url),
            )

    elif result.action == "started" and result.new_assignee_id:
        assignee = await User.get(result.new_assignee_id)
        await _private(
            assignee, teams.new_assignment(story.jira_key, review.slot, due, 0, url)
        )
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
            # A rescue is good news, so this one is allowed to be public.
            await teams.send_channel(
                teams.rescue_shoutout(rescuer.display_name, story.jira_key, url)
            )


async def announce_champion(sprint_name: str, user: User, points: int) -> None:
    await teams.send_channel(
        teams.sprint_champion(sprint_name, user.display_name, points, f"{settings.PUBLIC_URL}/recap")
    )