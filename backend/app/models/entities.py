"""Documents.

Reviews are embedded inside their story rather than kept in a separate
collection. A review is never looked at without its story, and the whole
sprint board becomes a single query instead of a three-way join. The same
reasoning puts assignment history inside the review and the sprint roster
inside the sprint.

Four collections do the work: users, sprints, stories, and two small ledgers
for points and activity.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated

import pymongo
from beanie import Document, Indexed, PydanticObjectId
from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------
class Role(StrEnum):
    MEMBER = "member"
    ADMIN = "admin"


class SprintState(StrEnum):
    FUTURE = "future"
    ACTIVE = "active"
    CLOSED = "closed"


class ReviewStatus(StrEnum):
    PENDING = "pending"        # waiting on its predecessor, or on the PR
    ACTIVE = "active"          # clock running
    COMPLETED = "completed"
    ESCALATED = "escalated"    # out of hops, needs a human


class Outcome(StrEnum):
    OPEN = "open"
    COMPLETED = "completed"
    BREACHED = "breached"
    HANDED_OVER = "handed_over"


class EventType(StrEnum):
    REVIEW_FLAGGED = "review_flagged"
    SPRINT_PAUSED = "sprint_paused"
    SPRINT_RESUMED = "sprint_resumed"
    SPRINT_IMPORTED = "sprint_imported"
    SPRINT_REMOVED = "sprint_removed"
    ROLE_CHANGED = "role_changed"
    MEMBER_AWAY = "member_away"
    ASSIGNED = "review_assigned"
    COMPLETED = "review_completed"
    BREACHED = "review_breached"
    REASSIGNED = "review_reassigned"
    RESCUED = "review_rescued"
    ESCALATED = "review_escalated"
    BADGE = "badge_earned"
    SPRINT_CLOSED = "sprint_closed"
    MEMBER_ADDED = "member_added"
    MEMBER_REMOVED = "member_removed"


# --------------------------------------------------------------------------
# Users
# --------------------------------------------------------------------------
class AtlassianTokens(BaseModel):
    """Stored encrypted by the app layer, never in plaintext."""

    access: str = ""
    refresh: str = ""
    expires_at: datetime | None = None
    cloud_id: str | None = None
    scopes: str | None = None


class BitbucketTokens(BaseModel):
    """Per-member Bitbucket OAuth tokens, encrypted at rest.

    Held per user rather than once for the workspace so nobody's access
    depends on one colleague's credential still existing.
    """

    access: str = ""
    refresh: str = ""
    expires_at: datetime | None = None
    account_id: str | None = None
    username: str | None = None


class User(Document):
    atlassian_account_id: Annotated[str, Indexed(unique=True)]
    display_name: str
    email: str | None = None
    avatar_url: str | None = None
    role: Role = Role.MEMBER

    is_active: bool = True
    accepts_reviews: bool = True
    max_concurrent_reviews: int = 3

    # Time off. Someone away is skipped by the assignment engine, and their
    # open reviews are handed on rather than quietly breaching while they are
    # on a beach.
    away_until: datetime | None = None
    away_reason: str | None = None

    bitbucket_uuid: str | None = None
    teams_webhook: str | None = None

    tokens: AtlassianTokens | None = None
    bitbucket: BitbucketTokens | None = None
    last_login_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "users"

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN

    @property
    def is_away(self) -> bool:
        if self.away_until is None:
            return False
        until = self.away_until
        if until.tzinfo is None:
            until = until.replace(tzinfo=UTC)
        return until > datetime.now(UTC)

    @property
    def available(self) -> bool:
        return self.is_active and self.accepts_reviews and not self.is_away


# --------------------------------------------------------------------------
# Sprints
# --------------------------------------------------------------------------
class Member(BaseModel):
    user_id: PydanticObjectId
    is_active: bool = True
    accepts_reviews: bool = True


class Sprint(Document):
    jira_sprint_id: Annotated[str | None, Indexed()] = None
    jira_board_id: str | None = None
    name: str
    goal: str | None = None
    state: SprintState = SprintState.FUTURE
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    # SLA policy, owned per sprint so a holiday week can be handled without a
    # deploy.
    sla_hours: int = 24
    max_hops: int = 2
    working_days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    holidays: list[date] = Field(default_factory=list)
    timezone: str = "UTC"
    scoring_weights: dict = Field(default_factory=dict)

    # Manual pause. Distinct from the weekend pause: this one is a deliberate
    # act by an admin - a release freeze, an outage, a team offsite - and it
    # holds every clock in the sprint until they lift it.
    is_paused: bool = False
    paused_at: datetime | None = None
    paused_by: PydanticObjectId | None = None
    pause_reason: str | None = None

    # Where this sprint's Jira lives, so issue links point somewhere real.
    site_url: str | None = None

    teams_webhook: str | None = None

    members: list[Member] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "sprints"

    def member_ids(self, active_only: bool = True) -> list[PydanticObjectId]:
        return [
            m.user_id for m in self.members if (m.is_active or not active_only)
        ]

    def member(self, user_id: PydanticObjectId) -> Member | None:
        return next((m for m in self.members if m.user_id == user_id), None)


# --------------------------------------------------------------------------
# Stories and their reviews
# --------------------------------------------------------------------------
class Assignment(BaseModel):
    """One person holding one review for one interval. Never mutated once
    closed - this list is the story timeline."""

    user_id: PydanticObjectId | None = None
    assigned_at: datetime
    released_at: datetime | None = None
    outcome: Outcome = Outcome.OPEN
    reason: str | None = None
    sla_seconds_held: int = 0


class Review(BaseModel):
    """One `PR Review - N` Jira sub-task and its clock."""

    slot: int
    jira_subtask_key: str | None = None
    status: ReviewStatus = ReviewStatus.PENDING
    assignee_id: PydanticObjectId | None = None

    started_at: datetime | None = None
    deadline_at: datetime | None = None
    completed_at: datetime | None = None

    sla_hours: int = 24
    hop_count: int = 0
    breach_count: int = 0
    was_rescue: bool = False

    comments_left: int = 0
    change_requests: int = 0

    points_awarded: int = 0
    score_receipt: dict | None = None

    # Admin escalation, separate from the automatic out-of-hops kind. The
    # note is public to the team so everyone can see why it is stuck.
    escalated_by: PydanticObjectId | None = None
    escalation_note: str | None = None
    escalated_at: datetime | None = None

    assignments: list[Assignment] = Field(default_factory=list)

    @property
    def open_assignment(self) -> Assignment | None:
        return next((a for a in self.assignments if a.outcome == Outcome.OPEN), None)

    @property
    def held_by(self) -> set[PydanticObjectId]:
        return {a.user_id for a in self.assignments if a.user_id}

    @property
    def breached_by(self) -> set[PydanticObjectId]:
        return {
            a.user_id
            for a in self.assignments
            if a.user_id and a.outcome == Outcome.BREACHED
        }


class SubTask(BaseModel):

    key: str
    summary: str
    kind: str = "work"
    status: str = ""
    done: bool = False
    assignee_id: PydanticObjectId | None = None
    slot: int | None = None


class PullRequest(BaseModel):
    """One pull request. A story can have several, across different repos."""

    id: str | None = None
    repo: str | None = None
    url: str | None = None
    title: str | None = None
    opened_at: datetime | None = None
    lines_changed: int = 0
    files_changed: int = 0
    state: str | None = None


class FlagReason(StrEnum):
    SUPERFICIAL = "superficial"
    MISSED_ISSUES = "missed_issues"
    WRONG_SCOPE = "wrong_scope"
    OTHER = "other"


class ReviewFlag(BaseModel):
    """A concern raised about a completed review.

    Visible only to admins and the reviewer being flagged. A flag is feedback,
    not a public verdict - surfacing it on shared screens would turn the
    leaderboard into a place people get called out, which is the one thing
    this product must not become.
    """

    raised_by: PydanticObjectId
    against_user_id: PydanticObjectId | None = None
    slot: int
    reason: FlagReason = FlagReason.OTHER
    message: str
    created_at: datetime = Field(default_factory=utcnow)
    resolved: bool = False
    resolved_by: PydanticObjectId | None = None
    resolution_note: str | None = None


class Story(Document):
    jira_key: Annotated[str, Indexed(unique=True)]
    jira_issue_id: str | None = None
    summary: str
    sprint_id: Annotated[PydanticObjectId | None, Indexed()] = None
    author_id: PydanticObjectId | None = None

    implementation_done_at: datetime | None = None

    subtasks: list[SubTask] = Field(default_factory=list)
    jira_status: str = ""
    ready_reason: str = ""
    ready_signal: str = ""

    # A story can span repos - backend and frontend changes for one ticket
    # are two pull requests, and the review covers both. Size and depth are
    # summed across all of them so the score reflects the real work.
    prs: list[PullRequest] = Field(default_factory=list)

    reviews: list[Review] = Field(default_factory=list)
    flags: list[ReviewFlag] = Field(default_factory=list)
    added_manually: bool = False
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "stories"
        indexes = [[("sprint_id", pymongo.ASCENDING), ("jira_key", pymongo.ASCENDING)]]

    def review(self, slot: int) -> Review | None:
        return next((r for r in self.reviews if r.slot == slot), None)

    @property
    def review_count(self) -> int:
        """One or two. Many stories legitimately need only a first review."""
        return len(self.reviews)

    @property
    def has_pr(self) -> bool:
        return any(pr.id for pr in self.prs)

    @property
    def lines_changed(self) -> int:
        """Summed across every repo - the review covers all of them."""
        return sum(pr.lines_changed for pr in self.prs)

    @property
    def files_changed(self) -> int:
        return sum(pr.files_changed for pr in self.prs)

    @property
    def primary_pr(self) -> PullRequest | None:
        """Largest PR, used where a single link has to be shown."""
        return max(self.prs, key=lambda p: p.lines_changed, default=None)

    @property
    def work_subtasks(self) -> list[SubTask]:
        return [t for t in self.subtasks if t.kind == "work"]

    @property
    def outstanding_work(self) -> list[SubTask]:
        return [t for t in self.work_subtasks if not t.done]

    @property
    def ready_for_review(self) -> bool:
        """Whether the review window should be open.

        Derived at import time and stored, so the board and the engine always
        agree about a story rather than each deciding for itself.
        """
        return bool(self.ready_signal) and self.ready_signal not in (
            "work_outstanding",
            "no_review_task",
        )

    def pr_for(self, repo: str, pr_id: str) -> PullRequest | None:
        return next(
            (p for p in self.prs if p.repo == repo and p.id == pr_id), None
        )


# --------------------------------------------------------------------------
# Ledgers
# --------------------------------------------------------------------------
class ScoreEntry(Document):
    """Append-only points ledger. Sprint attribution is explicit so a review
    raised on the last Friday lands somewhere deliberate."""

    user_id: Annotated[PydanticObjectId, Indexed()]
    sprint_id: Annotated[PydanticObjectId | None, Indexed()] = None
    story_id: PydanticObjectId | None = None
    slot: int | None = None
    points: int
    receipt: dict | None = None
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "score_entries"


class Event(Document):
    """Activity feed. `is_public` enforces celebration-only sharing: breaches
    are recorded for audit but never shown on a shared screen."""

    type: EventType
    sprint_id: Annotated[PydanticObjectId | None, Indexed()] = None
    actor_id: PydanticObjectId | None = None
    subject_user_id: PydanticObjectId | None = None
    story_id: PydanticObjectId | None = None
    slot: int | None = None
    message: str
    payload: dict | None = None
    is_public: bool = True
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "events"
        indexes = [[("sprint_id", pymongo.ASCENDING), ("created_at", pymongo.DESCENDING)]]


class UserBadge(Document):
    user_id: Annotated[PydanticObjectId, Indexed()]
    code: str
    sprint_id: PydanticObjectId | None = None
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "user_badges"


ALL_DOCUMENTS = [User, Sprint, Story, ScoreEntry, Event, UserBadge]