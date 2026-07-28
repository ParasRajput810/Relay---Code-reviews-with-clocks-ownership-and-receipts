import pytest
import pytest_asyncio
from datetime import timedelta

from beanie import init_beanie
from mongomock_motor import AsyncMongoMockClient

from app.models.entities import (
    ALL_DOCUMENTS,
    Member,
    PullRequest,
    Review,
    ReviewStatus,
    Sprint,
    SprintState,
    Story,
    User,
)
from app.services import review_engine as engine
from app.services import sla_clock as clock


@pytest_asyncio.fixture
async def db():
    client = AsyncMongoMockClient()
    await init_beanie(database=client["relay_test"], document_models=ALL_DOCUMENTS)
    yield


async def build(slots: int = 2, all_days: bool = False):
    users = []
    for i in range(5):
        user = User(atlassian_account_id=f"acct-{i}", display_name=f"User {i}")
        await user.insert()
        users.append(user)

    sprint = Sprint(
        name="Test sprint",
        state=SprintState.ACTIVE,
        sla_hours=24,
        max_hops=2,
        timezone="UTC",
        working_days=[0, 1, 2, 3, 4, 5, 6] if all_days else [0, 1, 2, 3, 4],
        members=[Member(user_id=u.id) for u in users],
    )
    await sprint.insert()

    story = Story(
        jira_key="TEST-1",
        summary="A story",
        sprint_id=sprint.id,
        author_id=users[0].id,
        implementation_done_at=clock.utcnow(),
        pr=PullRequest(id="1", repo="r", lines_changed=300, files_changed=8),
        reviews=[Review(slot=n) for n in range(1, slots + 1)],
    )
    await story.insert()
    return sprint, story, users


class TestSequencing:
    @pytest.mark.asyncio
    async def test_slot_one_starts_and_slot_two_waits(self, db):
        sprint, story, _ = await build()
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)

        assert story.review(1).status is ReviewStatus.ACTIVE
        assert story.review(1).assignee_id is not None
        assert story.review(1).deadline_at is not None
        assert story.review(2).status is ReviewStatus.PENDING
        assert story.review(2).assignee_id is None

    @pytest.mark.asyncio
    async def test_completing_slot_one_starts_slot_two(self, db):
        sprint, story, _ = await build()
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)

        result = await engine.complete_review(
            story, story.review(1), sprint, comments_left=5, change_requests=1
        )
        story = await Story.get(story.id)

        assert result.points > 0
        assert story.review(2).status is ReviewStatus.ACTIVE
        assert story.review(2).assignee_id is not None

    @pytest.mark.asyncio
    async def test_single_review_story_finishes_cleanly(self, db):
        sprint, story, _ = await build(slots=1)
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)

        result = await engine.complete_review(story, story.review(1), sprint, comments_left=3)
        story = await Story.get(story.id)

        assert story.review(1).status is ReviewStatus.COMPLETED
        assert "complete" in result.detail.lower()
        assert story.review_count == 1

    @pytest.mark.asyncio
    async def test_idempotent_begin(self, db):
        sprint, story, _ = await build()
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)
        started = story.review(1).started_at

        assert await engine.begin_cycle(story, sprint) is None
        story = await Story.get(story.id)
        assert story.review(1).started_at == started


class TestBreaching:
    @pytest.mark.asyncio
    async def test_breach_reassigns_away_from_author(self, db):
        sprint, story, _ = await build(all_days=True)
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)
        original = story.review(1).assignee_id

        story.review(1).started_at = clock.utcnow() - timedelta(hours=30)
        await story.save()

        results = await engine.sweep()
        story = await Story.get(story.id)

        assert len(results) == 1
        assert story.review(1).assignee_id != original
        assert story.review(1).assignee_id != story.author_id
        assert story.review(1).hop_count == 1
        assert story.review(1).status is ReviewStatus.ACTIVE

    @pytest.mark.asyncio
    async def test_escalates_after_max_hops(self, db):
        sprint, story, _ = await build(all_days=True)
        await engine.begin_cycle(story, sprint)

        for _ in range(3):
            story = await Story.get(story.id)
            if story.review(1).status is ReviewStatus.ESCALATED:
                break
            story.review(1).started_at = clock.utcnow() - timedelta(hours=30)
            await story.save()
            await engine.sweep()

        story = await Story.get(story.id)
        assert story.review(1).status is ReviewStatus.ESCALATED
        assert story.author_id not in story.review(1).held_by

    @pytest.mark.asyncio
    async def test_paused_clock_cannot_breach(self, db):
        sprint, story, _ = await build()
        sprint.working_days = []
        await sprint.save()
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)
        story.review(1).started_at = clock.utcnow() - timedelta(days=30)
        await story.save()

        assert await engine.sweep() == []


class TestRescue:
    @pytest.mark.asyncio
    async def test_rescue_reassigns_and_flags(self, db):
        sprint, story, users = await build()
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)

        rescuer = next(
            u for u in users if u.id not in (story.review(1).assignee_id, story.author_id)
        )
        await engine.rescue(story, story.review(1), sprint, rescuer.id)
        story = await Story.get(story.id)

        assert story.review(1).assignee_id == rescuer.id
        assert story.review(1).was_rescue is True

    @pytest.mark.asyncio
    async def test_author_cannot_rescue_own_pr(self, db):
        sprint, story, _ = await build()
        await engine.begin_cycle(story, sprint)
        story = await Story.get(story.id)

        with pytest.raises(ValueError):
            await engine.rescue(story, story.review(1), sprint, story.author_id)