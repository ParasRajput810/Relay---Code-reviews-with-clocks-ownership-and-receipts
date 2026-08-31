from __future__ import annotations

import contextlib
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

from app.core.config import DEFAULT_WORKING_DAYS
from app.integrations.bitbucket import BitbucketClient, BitbucketError, BitbucketNotConnected
from app.integrations.jira import JiraClient, JiraError
from app.models.entities import (
    Member,
    PullRequest,
    Review,
    ReviewStatus,
    Role,
    Sprint,
    SprintState,
    Story,
    SubTask,
    User,
)
from app.services import notifier, readiness, recap
from app.services import review_engine as engine
from app.services import sla_clock as clock

log = logging.getLogger(__name__)

DONE_CATEGORIES = {"done"}
DONE_NAMES = {"done", "closed", "resolved", "complete", "completed"}

MAX_REPOS_FIRST_SCAN = 12

PR_REVIEW_RE = re.compile(r"\bpr\s*[-_ ]?\s*review\b\D{0,4}(\d+)?", re.IGNORECASE)
IMPLEMENTATION_RE = re.compile(r"\bimplement", re.IGNORECASE)


@dataclass
class Report:
    """What the sync did. An import that silently skips half a board is worse
    than one that fails, so every skip carries its reason."""

    sprint: str = ""
    stories_created: int = 0
    stories_updated: int = 0
    reviews_created: int = 0
    members_added: int = 0
    prs_linked: int = 0
    clocks_started: int = 0
    reviews_completed: int = 0
    skipped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "sprint": self.sprint,
            "stories_created": self.stories_created,
            "stories_updated": self.stories_updated,
            "reviews_created": self.reviews_created,
            "members_added": self.members_added,
            "prs_linked": self.prs_linked,
            "clocks_started": self.clocks_started,
            "reviews_completed": self.reviews_completed,
            "skipped": self.skipped[:50],
            "notes": self.notes[:50],
        }


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------
def is_done(fields: dict) -> bool:
    status = fields.get("status") or {}
    category = ((status.get("statusCategory") or {}).get("key") or "").lower()
    return category in DONE_CATEGORIES or (status.get("name") or "").lower() in DONE_NAMES


def review_slot(summary: str) -> int | None:  # noqa: D401 - delegates
    return readiness.review_slot(summary)


def _legacy_review_slot(summary: str) -> int | None:
    """Which slot a sub-task name refers to.

    A bare "PR Review" with no number counts as slot 1 - plenty of teams only
    number them when there are two.
    """
    match = PR_REVIEW_RE.search(summary or "")
    if not match:
        return None
    if match.group(1):
        with contextlib.suppress(ValueError):
            n = int(match.group(1))
            return n if 1 <= n <= 2 else None
        return None
    return 1


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    with contextlib.suppress(ValueError):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return None


async def upsert_user(person: dict | None) -> User | None:
    if not person:
        return None
    account_id = person.get("accountId")
    if not account_id:
        return None

    user = await User.find_one(User.atlassian_account_id == account_id)
    avatar = (person.get("avatarUrls") or {}).get("48x48")

    if user is None:
        user = User(
            atlassian_account_id=account_id,
            display_name=person.get("displayName") or "Unknown",
            email=person.get("emailAddress"),
            avatar_url=avatar,
            role=Role.MEMBER,
        )
        await user.insert()
    else:
        changed = False
        if person.get("displayName") and user.display_name != person["displayName"]:
            user.display_name = person["displayName"]
            changed = True
        if avatar and user.avatar_url != avatar:
            user.avatar_url = avatar
            changed = True
        if changed:
            await user.save()
    return user


# --------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------
async def import_sprint(
    jira: JiraClient,
    board_id: str,
    jira_sprint_id: str,
    *,
    sla_hours: int = 24,
    timezone_name: str = "UTC",
) -> tuple[Sprint, Report]:
    report = Report()

    remote = next(
        (
            s
            for s in await jira.sprints(board_id, state="active,future,closed")
            if str(s.get("id")) == str(jira_sprint_id)
        ),
        None,
    )
    if remote is None:
        raise JiraError(f"Sprint {jira_sprint_id} was not found on board {board_id}")

    sprint = await Sprint.find_one(Sprint.jira_sprint_id == str(jira_sprint_id))
    if sprint is None:
        sprint = Sprint(
            jira_sprint_id=str(jira_sprint_id),
            jira_board_id=str(board_id),
            name=remote.get("name") or f"Sprint {jira_sprint_id}",
            sla_hours=sla_hours,
            timezone=timezone_name,
            working_days=list(DEFAULT_WORKING_DAYS),
        )
        await sprint.insert()

    sprint.name = remote.get("name") or sprint.name
    sprint.goal = remote.get("goal")
    sprint.jira_board_id = str(board_id)
    sprint.starts_at = parse_dt(remote.get("startDate"))
    sprint.ends_at = parse_dt(remote.get("endDate"))

    state = (remote.get("state") or "future").lower()
    if state == "active":
        # Exactly one sprint may be active, or the active-sprint lookup picks
        # arbitrarily.
        for other in await Sprint.find(Sprint.state == SprintState.ACTIVE).to_list():
            if other.id != sprint.id:
                other.state = SprintState.CLOSED
                await other.save()
        sprint.state = SprintState.ACTIVE
    elif state == "closed":
        sprint.state = SprintState.CLOSED
    else:
        sprint.state = SprintState.FUTURE

    await sprint.save()
    report.sprint = sprint.name

    await import_stories(jira, sprint, report)
    return sprint, report


async def import_stories(jira: JiraClient, sprint: Sprint, report: Report) -> None:
    # Pass the board so the board-scoped issue route can be used first.
    issues = await jira.sprint_issues(sprint.jira_sprint_id, sprint.jira_board_id)

    # Sub-tasks arrive as first-class issues alongside their parents, so index
    # by parent key rather than trusting the parent's `subtasks` field, which
    # omits the status we need.
    children_by_parent: dict[str, list[dict]] = {}
    parents: list[dict] = []

    for issue in issues:
        fields = issue.get("fields") or {}
        parent = fields.get("parent")
        if parent and parent.get("key"):
            children_by_parent.setdefault(parent["key"], []).append(issue)
        else:
            parents.append(issue)

    # A sub-task can be on the sprint while its parent is not returned. Rather
    # than fetch that parent - which lives on the platform API and needs
    # scopes a granular-only token does not carry - rebuild it from the
    # `parent` object Jira already embeds in every sub-task. It carries the
    # key and summary, which is everything a story record needs.
    known = {i.get("key") for i in parents}
    for parent_key, kids in children_by_parent.items():
        if parent_key in known:
            continue

        stub = next(
            (
                (kid.get("fields") or {}).get("parent")
                for kid in kids
                if (kid.get("fields") or {}).get("parent")
            ),
            None,
        )
        if stub and stub.get("key"):
            stub_fields = stub.get("fields") or {}
            parents.append(
                {
                    "id": stub.get("id"),
                    "key": stub["key"],
                    "fields": {
                        "summary": stub_fields.get("summary") or stub["key"],
                        "issuetype": stub_fields.get("issuetype") or {},
                        "status": stub_fields.get("status") or {},
                        # The embedded parent carries no people, so the author
                        # is taken from whoever holds the implementation
                        # sub-task instead.
                        "assignee": None,
                        "creator": None,
                        "reporter": None,
                    },
                }
            )
            continue

        try:
            parents.append(await jira.issue(parent_key))
        except JiraError as exc:
            report.skipped.append(f"{parent_key}: {exc}")

    roster: set = set()

    for issue in parents:
        key = issue.get("key")
        fields = issue.get("fields") or {}
        issue_type = ((fields.get("issuetype") or {}).get("name") or "").lower()
        if "subtask" in issue_type.replace("-", ""):
            continue

        children = children_by_parent.get(key, [])
        if not children:
            for stub in fields.get("subtasks") or []:
                with contextlib.suppress(JiraError):
                    children.append(await jira.issue(stub["key"]))

        inventory: list[dict] = []
        for child in children:
            cf = child.get("fields") or {}
            summary_text = cf.get("summary") or ""
            inventory.append(
                {
                    "key": child.get("key") or "",
                    "summary": summary_text,
                    "kind": str(readiness.classify(summary_text)),
                    "status": readiness.status_name(cf),
                    "done": readiness.is_done(cf),
                    "slot": readiness.review_slot(summary_text),
                    "assignee": cf.get("assignee"),
                }
            )

        slots = [(t["slot"], t) for t in inventory if t["slot"]]
        if not slots:
            found = [t["summary"] for t in inventory]
            story_status = readiness.status_name(fields)
            if readiness.READY_STATUS_RE.search(story_status or ""):
                slots = [(1, {"key": None, "summary": "PR Review", "kind": "review",
                              "status": story_status, "done": False, "slot": 1,
                              "assignee": None})]
                report.notes.append(
                    f"{key}: status '{story_status}' but no PR Review sub-task — "
                    "tracking with an implicit review"
                )
            else:
                report.skipped.append(
                    f"{key}: no 'PR Review' sub-task"
                    + (f" — sub-tasks found: {', '.join(found[:6])}" if found else "")
                )
                continue

        story = await Story.find_one(Story.jira_key == key)
        author = await upsert_user(
            fields.get("assignee") or fields.get("creator") or fields.get("reporter")
        )
        if author is None:
            for task in inventory:
                if task["kind"] == "work" and task.get("assignee"):
                    author = await upsert_user(task["assignee"])
                    if author:
                        break
        if author:
            roster.add(author.id)

        if story is None:
            story = Story(jira_key=key, summary=fields.get("summary") or key)
            report.stories_created += 1
        else:
            report.stories_updated += 1

        story.jira_issue_id = issue.get("id")
        story.summary = fields.get("summary") or story.summary
        story.jira_status = readiness.status_name(fields)
        story.sprint_id = sprint.id
        if author:
            story.author_id = author.id

        subtasks: list[SubTask] = []
        for task in inventory:
            assignee = await upsert_user(task.get("assignee"))
            if assignee:
                roster.add(assignee.id)
            subtasks.append(
                SubTask(
                    key=task["key"],
                    summary=task["summary"],
                    kind=task["kind"],
                    status=task["status"],
                    done=task["done"],
                    assignee_id=assignee.id if assignee else None,
                    slot=task["slot"],
                )
            )
        story.subtasks = subtasks

        verdict = readiness.assess(
            subtasks=[
                {"summary": t.summary, "done": t.done, "key": t.key} for t in subtasks
            ],
            story_status=story.jira_status,
            has_pr=story.has_pr,
        )
        story.ready_reason = verdict.reason
        story.ready_signal = verdict.signal

        if verdict.ready and not story.implementation_done_at:
            story.implementation_done_at = clock.utcnow()

        seen: set[int] = set()
        for slot, task in sorted(slots, key=lambda pair: pair[0]):
            if slot in seen:
                report.skipped.append(
                    f"{task['key']}: duplicate PR Review {slot} on {key}"
                )
                continue
            seen.add(slot)

            review = story.review(slot)
            if review is None:
                review = Review(slot=slot, sla_hours=sprint.sla_hours)
                story.reviews.append(review)
                report.reviews_created += 1

            review.jira_subtask_key = task["key"]

            # Adopt Jira's assignee only before the clock starts; afterwards
            # Relay owns the assignment.
            if review.status == ReviewStatus.PENDING and task.get("assignee"):
                assignee = await upsert_user(task["assignee"])
                if assignee:
                    review.assignee_id = assignee.id

        story.reviews.sort(key=lambda r: r.slot)
        if story.id is None:
            await story.insert()
        else:
            await story.save()

    # Anyone touching sprint work is eligible to review it.
    existing = {m.user_id for m in sprint.members}
    for user_id in roster:
        if user_id not in existing:
            sprint.members.append(Member(user_id=user_id))
            report.members_added += 1
    if report.members_added:
        await sprint.save()


# --------------------------------------------------------------------------
# Bitbucket
# --------------------------------------------------------------------------
async def link_pull_requests(
    sprint: Sprint, report: Report, client: BitbucketClient | None
) -> None:
    """Attach pull requests to stories by Jira key.

    Without this the clock never starts: reviewing a story with no code to
    look at is not a thing. The key is read from the branch name, PR title,
    then description - so `feature/PAY-412-ledgers` is enough.

    The client is whichever member triggered the sync, reading Bitbucket as
    themselves.
    """
    if client is None:
        report.notes.append(
            "Bitbucket is not connected, so no pull requests were linked and no "
            "review clocks can start. Connect Bitbucket from the Jira admin page."
        )
        return

    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    by_key = {s.jira_key: s for s in stories}
    if not by_key:
        return

    try:
        repos = await client.repositories()
    except BitbucketNotConnected as exc:
        report.notes.append(str(exc))
        return
    except BitbucketError as exc:
        report.notes.append(str(exc))
        return

    known_repos = {pr.repo for story in stories for pr in story.prs if pr.repo}
    if known_repos:
        candidates = [r for r in repos if r.get("slug") in known_repos]
        extra = [r for r in repos if r.get("slug") not in known_repos][:5]
        repos = candidates + extra
    else:
        repos = repos[:MAX_REPOS_FIRST_SCAN]

    # A story can legitimately have a pull request in several repos - a
    # backend change and a frontend change for one ticket. All of them are
    # attached, and their sizes sum, because the review covers the lot.
    for repo in repos:
        slug = repo.get("slug")
        if not slug:
            continue
        try:
            prs = await client.open_pull_requests(slug)
        except BitbucketError as exc:
            report.skipped.append(f"{slug}: {exc}")
            continue

        for pr in prs:
            key = pr.get("jira_key")
            story = by_key.get(key) if key else None
            if story is None:
                continue

            existing = story.pr_for(slug, pr["pr_id"])
            is_new = existing is None
            if existing is None:
                existing = PullRequest(id=pr["pr_id"], repo=slug)
                story.prs.append(existing)

            changed = (
                existing.url != pr["url"]
                or existing.title != pr["title"]
                or existing.state != pr.get("state")
            )

            existing.url = pr["url"]
            existing.title = pr["title"]
            existing.state = pr.get("state")
            existing.opened_at = existing.opened_at or parse_dt(
                pr.get("created_on")
            ) or clock.utcnow()

            needs_size = is_new or changed or existing.lines_changed == 0
            if needs_size:
                stats = await client.pr_diffstat(slug, pr["pr_id"])
                if stats:
                    existing.lines_changed = stats.get(
                        "lines_changed", existing.lines_changed
                    )
                    existing.files_changed = stats.get(
                        "files_changed", existing.files_changed
                    )

            # A raised PR is itself evidence implementation finished, even if
            # nobody remembered to tick the sub-task.
            if not story.implementation_done_at:
                story.implementation_done_at = existing.opened_at

            if is_new or changed or needs_size:
                await story.save()
            if is_new:
                report.prs_linked += 1

    unlinked = [k for k, s in by_key.items() if not s.has_pr]
    if unlinked:
        report.notes.append(
            f"{len(unlinked)} story/stories have no matching pull request "
            f"({', '.join(unlinked[:5])}{'…' if len(unlinked) > 5 else ''}). "
            "Put the Jira key in the branch name or PR title."
        )


async def subtask_status_map(
    jira: JiraClient, sprint: Sprint, report: Report | None = None
) -> dict[str, dict]:
    if not sprint.jira_sprint_id:
        return {}
    try:
        issues = await jira.sprint_issues(sprint.jira_sprint_id, sprint.jira_board_id)
    except JiraError as exc:
        if report is not None:
            report.skipped.append(f"sprint listing: {exc}")
        return {}
    return {
        issue["key"]: (issue.get("fields") or {})
        for issue in issues
        if issue.get("key")
    }



async def reconcile(
    jira: JiraClient,
    sprint: Sprint,
    report: Report | None = None,
    bitbucket: BitbucketClient | None = None,
    subtask_status: dict[str, dict] | None = None,
) -> Report:
    report = report or Report(sprint=sprint.name)

    # Link PRs first: the clock cannot start without one.
    await link_pull_requests(sprint, report, bitbucket)

    if subtask_status is None:
        subtask_status = await subtask_status_map(jira, sprint, report)

    for story in await Story.find(Story.sprint_id == sprint.id).to_list():
        results = await engine.begin_cycle(story, sprint)
        started = [r for r in results if r.action == "started"]
        if started:
            report.clocks_started += len(started)
            story = await Story.get(story.id)

        for review in sorted(story.reviews, key=lambda r: r.slot):
            if not review.jira_subtask_key or review.status == ReviewStatus.COMPLETED:
                continue

            fields = subtask_status.get(review.jira_subtask_key)
            if fields is None:
                try:
                    fields = (await jira.issue(review.jira_subtask_key)).get("fields") or {}
                except JiraError as exc:
                    report.skipped.append(f"{review.jira_subtask_key}: {exc}")
                    continue

            jira_done = is_done(fields)

            # Auto-detect: has the assigned reviewer approved the PR in Bitbucket?
            pr_approved = False
            comments = change_requests = None
            if bitbucket is not None and story.prs:
                totals = {"comments_left": 0, "change_requests": 0}
                seen_any = False
                approver_ids: set = set()
                for pr in story.prs:
                    if not (pr.id and pr.repo):
                        continue
                    try:
                        activity = await bitbucket.pr_activity(pr.repo, pr.id)
                        totals["comments_left"] += activity.get("comments_left", 0)
                        totals["change_requests"] += activity.get("change_requests", 0)
                        # pr_activity should expose approver bitbucket uuids/account ids
                        for a in activity.get("approvals", []) or []:
                            if a:
                                approver_ids.add(a)
                        seen_any = True
                    except BitbucketError:
                        continue
                if seen_any:
                    comments = totals["comments_left"]
                    change_requests = totals["change_requests"]
                    # If the person who holds the review has approved, that IS the review.
                    reviewer = await User.get(review.assignee_id) if review.assignee_id else None
                    reviewer_keys = {
                        k for k in (
                            getattr(reviewer, "bitbucket_uuid", None),
                            getattr(getattr(reviewer, "bitbucket", None), "account_id", None),
                            getattr(getattr(reviewer, "bitbucket", None), "username", None),
                        ) if k
                    }
                    pr_approved = bool(reviewer_keys & approver_ids)

            if not (jira_done or pr_approved):
                continue

            if review.status == ReviewStatus.PENDING:
                await engine.start_review(
                    story, review, sprint,
                    reason="Imported from Jira, already complete",
                )

            result = await engine.complete_review(
                story, review, sprint,
                comments_left=comments, change_requests=change_requests,
            )
            await recap.evaluate_badges(story, review)
            report.reviews_completed += 1
            await notifier.dispatch(result)

    return report


async def sync_active(
    jira: JiraClient, bitbucket: BitbucketClient | None = None
) -> Report:
    sprint = await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
    if sprint is None:
        return Report(notes=["No active sprint in Relay. Import one first."])
    if not sprint.jira_sprint_id:
        return Report(sprint=sprint.name, notes=["This sprint did not come from Jira."])

    report = Report(sprint=sprint.name)
    await import_stories(jira, sprint, report)
    statuses = await subtask_status_map(jira, sprint, report)
    await reconcile(jira, sprint, report, bitbucket, subtask_status=statuses)
    return report


async def import_single_story(
    jira: JiraClient,
    sprint: Sprint,
    jira_key: str,
    bitbucket: BitbucketClient | None = None,
) -> Report:
    """Pull one issue into a sprint by key.

    For work that needs review tracked but is not on the sprint board - a
    hotfix, a carry-over, something from another project.
    """
    report = Report(sprint=sprint.name)

    try:
        issue = await jira.issue(jira_key)
    except JiraError as exc:
        report.skipped.append(f"{jira_key}: {exc}")
        return report

    fields = issue.get("fields") or {}
    children: list[dict] = []
    for stub in fields.get("subtasks") or []:
        with contextlib.suppress(JiraError):
            children.append(await jira.issue(stub["key"]))

    slots = [
        (review_slot((c.get("fields") or {}).get("summary", "")), c) for c in children
    ]
    slots = [(n, c) for n, c in slots if n]
    if not slots:
        found = [(c.get("fields") or {}).get("summary", "?") for c in children]
        report.skipped.append(
            f"{jira_key}: no 'PR Review' sub-task"
            + (f" - sub-tasks found: {', '.join(found[:6])}" if found else "")
        )
        return report

    story = await Story.find_one(Story.jira_key == jira_key)
    author = await upsert_user(
        fields.get("assignee") or fields.get("creator") or fields.get("reporter")
    )

    if story is None:
        story = Story(jira_key=jira_key, summary=fields.get("summary") or jira_key)
        report.stories_created += 1
    else:
        report.stories_updated += 1

    story.jira_issue_id = issue.get("id")
    story.summary = fields.get("summary") or story.summary
    story.sprint_id = sprint.id
    story.added_manually = True
    if author:
        story.author_id = author.id

    for child in children:
        child_fields = child.get("fields") or {}
        if IMPLEMENTATION_RE.search(child_fields.get("summary") or "") and is_done(
            child_fields
        ):
            story.implementation_done_at = story.implementation_done_at or clock.utcnow()

    seen: set[int] = set()
    for slot, child in sorted(slots, key=lambda pair: pair[0]):
        if slot in seen:
            continue
        seen.add(slot)
        review = story.review(slot)
        if review is None:
            review = Review(slot=slot, sla_hours=sprint.sla_hours)
            story.reviews.append(review)
            report.reviews_created += 1
        review.jira_subtask_key = child.get("key")
        assignee = await upsert_user((child.get("fields") or {}).get("assignee"))
        if assignee and review.status == ReviewStatus.PENDING:
            review.assignee_id = assignee.id

    story.reviews.sort(key=lambda r: r.slot)
    if story.id is None:
        await story.insert()
    else:
        await story.save()

    # Roster anyone this story brought in, then link PRs and start clocks.
    roster_ids = {story.author_id} | {
        r.assignee_id for r in story.reviews if r.assignee_id
    }
    existing = {m.user_id for m in sprint.members}
    for user_id in roster_ids:
        if user_id and user_id not in existing:
            sprint.members.append(Member(user_id=user_id))
            report.members_added += 1
    if report.members_added:
        await sprint.save()

    await link_pull_requests(sprint, report, bitbucket)

    story = await Story.get(story.id)
    results = await engine.begin_cycle(story, sprint)
    report.clocks_started += sum(1 for r in results if r.action == "started")

    return report


async def people_on_sprint(jira: JiraClient, sprint: Sprint) -> list[dict]:
    """Everyone Jira associates with this sprint's work.

    Pull requests only reveal people who write code, so a product owner or a
    QA lead never shows up there. Jira sees them: they are reporters,
    creators and watchers on the same stories. This is the source that finds
    the people who need to *watch* reviews rather than do them.

    Uses the Agile API only, since the platform user-search endpoints need
    scopes a granular-only token does not carry.
    """
    found: dict[str, dict] = {}

    def remember(person: dict | None, role: str) -> None:
        if not person:
            return
        account = person.get("accountId")
        if not account:
            return
        entry = found.setdefault(
            account,
            {
                "account_id": account,
                "display_name": person.get("displayName") or "Unknown",
                "email": person.get("emailAddress"),
                "avatar_url": (person.get("avatarUrls") or {}).get("48x48"),
                "roles": set(),
                "seen": 0,
            },
        )
        entry["roles"].add(role)
        entry["seen"] += 1

    try:
        issues = await jira.sprint_issues(sprint.jira_sprint_id, sprint.jira_board_id)
    except JiraError:
        return []

    for issue in issues:
        fields = issue.get("fields") or {}
        remember(fields.get("assignee"), "assignee")
        remember(fields.get("reporter"), "reporter")
        remember(fields.get("creator"), "creator")

    people = []
    for entry in found.values():
        entry["roles"] = sorted(entry["roles"])
        people.append(entry)
    people.sort(key=lambda p: (-p["seen"], p["display_name"].lower()))
    return people