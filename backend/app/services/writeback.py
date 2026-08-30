from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.core.config import settings
from app.integrations import bitbucket as bb
from app.integrations.bitbucket import BitbucketError
from app.integrations.jira import JiraError, client_for_user
from app.models.entities import Review, Story, User

log = logging.getLogger(__name__)


@dataclass
class WriteBackResult:
    jira_updated: bool = False
    jira_commented: bool = False
    bitbucket_updated: bool = False
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "jira_updated": self.jira_updated,
            "jira_commented": self.jira_commented,
            "bitbucket_updated": self.bitbucket_updated,
            "notes": self.notes,
        }


async def mirror_reassignment(
    *,
    acting_user: User,
    story: Story,
    review: Review,
    new_reviewer: User,
    previous_reviewer: User | None,
    reason: str,
) -> WriteBackResult:
    result = WriteBackResult()

    if not settings.JIRA_WRITEBACK:
        result.notes.append(
            "Jira write-back is off (JIRA_WRITEBACK=false), so Jira still shows "
            "the previous assignee."
        )
    elif not review.jira_subtask_key:
        result.notes.append("This review has no Jira sub-task to update.")
    else:
        try:
            jira = await client_for_user(acting_user)
            await jira.assign_issue(
                review.jira_subtask_key, new_reviewer.atlassian_account_id
            )
            result.jira_updated = True

            previous_name = (
                previous_reviewer.display_name if previous_reviewer else "nobody"
            )
            await jira.add_comment(
                review.jira_subtask_key,
                f"Reassigned from {previous_name} to {new_reviewer.display_name} "
                f"by {acting_user.display_name} via Relay. {reason}",
            )
            result.jira_commented = True
        except JiraError as exc:
            result.notes.append(f"Jira: {exc}")

    if not bb.is_connected(acting_user):
        result.notes.append("Bitbucket is not connected, so its reviewers are unchanged.")
    elif not story.prs:
        result.notes.append("No pull request linked, so there is nothing to update.")
    elif not new_reviewer.bitbucket_uuid:
        result.notes.append(
            f"{new_reviewer.display_name} has not connected Bitbucket, so Relay "
            "does not know who they are there."
        )
    else:
        client = bb.for_user(acting_user)
        updated = 0
        for pr in story.prs:
            if not (pr.id and pr.repo):
                continue
            try:
                await client.set_reviewer(
                    pr.repo,
                    pr.id,
                    add_uuid=new_reviewer.bitbucket_uuid,
                    remove_uuid=(
                        previous_reviewer.bitbucket_uuid if previous_reviewer else None
                    ),
                )
                updated += 1
            except BitbucketError as exc:
                result.notes.append(f"{pr.repo}#{pr.id}: {exc}")
        result.bitbucket_updated = updated > 0
        if updated:
            result.notes.append(
                f"Reviewers updated on {updated} pull request"
                f"{'' if updated == 1 else 's'}."
            )

    return result