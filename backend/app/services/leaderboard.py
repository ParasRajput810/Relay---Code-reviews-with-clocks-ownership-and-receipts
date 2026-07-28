"""Standings, streaks and personal stats.

Ranking is by points, but four other sort keys are exposed because points
alone flatten different kinds of good behaviour. Someone who reviews rarely
but rescues often should be able to find the column where they are winning.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from beanie import PydanticObjectId

from app.models.entities import (
    ReviewStatus,
    ScoreEntry,
    Sprint,
    Story,
    User,
    UserBadge,
)
from app.services import sla_clock as clock


async def _points_by_user(sprint_id: PydanticObjectId, before=None) -> dict:
    match: dict = {"sprint_id": sprint_id}
    if before is not None:
        match["created_at"] = {"$lt": before}
    rows = await ScoreEntry.aggregate(
        [{"$match": match}, {"$group": {"_id": "$user_id", "total": {"$sum": "$points"}}}]
    ).to_list()
    return {row["_id"]: int(row["total"] or 0) for row in rows}


async def _completed(sprint_id: PydanticObjectId) -> list[tuple]:
    """(assignee_id, review) for every completed review in the sprint."""
    stories = await Story.find(Story.sprint_id == sprint_id).to_list()
    out = []
    for story in stories:
        for review in story.reviews:
            if review.status == ReviewStatus.COMPLETED and review.assignee_id:
                out.append((review.assignee_id, review))
    return out


async def standings(sprint: Sprint, before=None) -> list[dict]:
    ids = sprint.member_ids()
    users = {u.id: u for u in await User.find({"_id": {"$in": ids}}).to_list()}
    points = await _points_by_user(sprint.id, before)

    done: dict = defaultdict(int)
    on_time: dict = defaultdict(int)
    speed: dict = defaultdict(float)
    rescues: dict = defaultdict(int)

    for user_id, review in await _completed(sprint.id):
        # Mongo drivers can hand back naive datetimes; normalise before
        # comparing or the historical rank query blows up.
        if (
            before is not None
            and review.completed_at
            and clock.ensure_utc(review.completed_at) >= before
        ):
            continue
        done[user_id] += 1
        speed[user_id] += float((review.score_receipt or {}).get("speed_ratio", 0.0))
        if review.breach_count == 0:
            on_time[user_id] += 1
        if review.was_rescue:
            rescues[user_id] += 1

    badge_rows = await UserBadge.find(UserBadge.sprint_id == sprint.id).to_list()
    badges: dict = defaultdict(list)
    for row in badge_rows:
        badges[row.user_id].append(row.code)

    rows = []
    for user_id, user in users.items():
        n = done[user_id]
        rows.append(
            {
                "user": user,
                "points": points.get(user_id, 0),
                "reviews_completed": n,
                "sla_hit_rate": round(on_time[user_id] / n, 4) if n else 0.0,
                "avg_speed_ratio": round(speed[user_id] / n, 4) if n else 0.0,
                "rescues": rescues[user_id],
                "badges": badges[user_id],
            }
        )

    rows.sort(key=lambda r: (-r["points"], -r["reviews_completed"], r["user"].display_name))
    for i, row in enumerate(rows, start=1):
        row["rank"] = i
    return rows


async def standings_with_movement(sprint: Sprint) -> list[dict]:
    """Adds yesterday's rank so the board can show up/down arrows."""
    today = await standings(sprint)
    yesterday = await standings(sprint, before=clock.utcnow() - timedelta(days=1))
    was = {r["user"].id: r["rank"] for r in yesterday}
    for row in today:
        prev = was.get(row["user"].id)
        row["previous_rank"] = prev
        row["movement"] = (prev - row["rank"]) if prev else 0
    return today


async def streaks(user_id: PydanticObjectId) -> tuple[int, int]:
    """Consecutive reviews completed inside the window: current and best.

    Counted across sprints deliberately - the habit is the point, and
    resetting it every fortnight would punish people for the calendar.
    """
    stories = await Story.find({"reviews.assignee_id": user_id}).to_list()
    reviews = [
        r
        for s in stories
        for r in s.reviews
        if r.assignee_id == user_id and r.status == ReviewStatus.COMPLETED and r.completed_at
    ]
    reviews.sort(key=lambda r: r.completed_at)

    current = best = 0
    for review in reviews:
        if review.breach_count == 0:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return current, best


async def open_review_count(user_id: PydanticObjectId) -> int:
    stories = await Story.find(
        {"reviews": {"$elemMatch": {"assignee_id": user_id, "status": ReviewStatus.ACTIVE.value}}}
    ).to_list()
    return sum(
        1
        for s in stories
        for r in s.reviews
        if r.assignee_id == user_id and r.status == ReviewStatus.ACTIVE
    )


async def trend(user_id: PydanticObjectId, limit: int = 6) -> list[dict]:
    sprints = await Sprint.find_all().sort(-Sprint.starts_at).limit(limit).to_list()
    out = []
    for sprint in reversed(sprints):
        rows = await ScoreEntry.aggregate(
            [
                {"$match": {"sprint_id": sprint.id, "user_id": user_id}},
                {"$group": {"_id": None, "total": {"$sum": "$points"}}},
            ]
        ).to_list()
        out.append(
            {"sprint": sprint.name, "points": int(rows[0]["total"]) if rows else 0}
        )
    return out


async def my_stats(user: User, sprint: Sprint | None) -> dict:
    current, best = await streaks(user.id)
    rank = points = points_to_next = None
    completed = rescues = 0
    hit_rate = 0.0

    if sprint:
        rows = await standings(sprint)
        for row in rows:
            if row["user"].id == user.id:
                rank = row["rank"]
                points = row["points"]
                completed = row["reviews_completed"]
                hit_rate = row["sla_hit_rate"]
                rescues = row["rescues"]
                if rank > 1:
                    points_to_next = max(0, rows[rank - 2]["points"] - row["points"] + 1)
                break

    return {
        "points": points or 0,
        "rank": rank,
        "points_to_next_rank": points_to_next,
        "reviews_completed": completed,
        "sla_hit_rate": hit_rate,
        "current_streak": current,
        "best_streak": best,
        "rescues": rescues,
        "open_reviews": await open_review_count(user.id),
        "trend": await trend(user.id),
    }
