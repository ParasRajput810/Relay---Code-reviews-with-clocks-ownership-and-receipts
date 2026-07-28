"""Badges and the end-of-sprint recap.

Every award here is positive. There is deliberately no "slowest reviewer" and
no "most breaches" - a public board that can humiliate you is one people
quietly stop opening, and this whole product depends on people opening it.

The badge catalogue is a constant rather than a collection: it is code, it
changes with a deploy, and it never needs a migration.
"""

from __future__ import annotations

from beanie import PydanticObjectId

from app.models.entities import (
    EventType,
    Review,
    ReviewStatus,
    Sprint,
    SprintState,
    Story,
    UserBadge,
)
from app.services import leaderboard as lb
from app.services import review_engine as engine
from app.services import sla_clock as clock

BADGES: dict[str, dict] = {
    "first_review": {
        "name": "First Contact",
        "description": "Completed your first review in Relay.",
        "tier": "bronze",
    },
    "early_bird": {
        "name": "Early Bird",
        "description": "Finished a review inside the first quarter of its window.",
        "tier": "silver",
    },
    "rescuer": {
        "name": "Rescuer",
        "description": "Picked up a review someone else let lapse.",
        "tier": "silver",
    },
    "deep_diver": {
        "name": "Deep Diver",
        "description": "Left ten or more remarks on a single review.",
        "tier": "gold",
    },
    "streak_5": {
        "name": "On a Roll",
        "description": "Five consecutive reviews inside the window.",
        "tier": "silver",
    },
    "streak_15": {
        "name": "Unbroken",
        "description": "Fifteen consecutive reviews inside the window.",
        "tier": "gold",
    },
    "heavy_lifter": {
        "name": "Heavy Lifter",
        "description": "Reviewed a pull request over 500 lines.",
        "tier": "gold",
    },
}


async def award(user_id: PydanticObjectId, code: str, sprint_id) -> bool:
    if code not in BADGES:
        return False
    exists = await UserBadge.find_one(
        UserBadge.user_id == user_id,
        UserBadge.code == code,
        UserBadge.sprint_id == sprint_id,
    )
    if exists:
        return False
    await UserBadge(user_id=user_id, code=code, sprint_id=sprint_id).insert()
    await engine.record(
        type=EventType.BADGE,
        message=f"{BADGES[code]['name']} unlocked",
        sprint_id=sprint_id,
        subject_user_id=user_id,
        payload={"badge": code, "name": BADGES[code]["name"]},
    )
    return True


async def evaluate_badges(story: Story, review: Review) -> list[str]:
    """Run after a review completes. Cheap enough to do inline."""
    if not review.assignee_id:
        return []

    user_id = review.assignee_id
    sprint_id = story.sprint_id
    earned: list[str] = []

    total = await Story.find(
        {
            "reviews": {
                "$elemMatch": {
                    "assignee_id": user_id,
                    "status": ReviewStatus.COMPLETED.value,
                }
            }
        }
    ).count()
    if total <= 1 and await award(user_id, "first_review", sprint_id):
        earned.append("first_review")

    if (review.score_receipt or {}).get("speed_ratio", 0) >= 0.75 and await award(
        user_id, "early_bird", sprint_id
    ):
        earned.append("early_bird")

    if review.was_rescue and await award(user_id, "rescuer", sprint_id):
        earned.append("rescuer")

    if review.comments_left >= 10 and await award(user_id, "deep_diver", sprint_id):
        earned.append("deep_diver")

    if story.lines_changed >= 500 and await award(user_id, "heavy_lifter", sprint_id):
        earned.append("heavy_lifter")

    current, _ = await lb.streaks(user_id)
    if current >= 15 and await award(user_id, "streak_15", sprint_id):
        earned.append("streak_15")
    elif current >= 5 and await award(user_id, "streak_5", sprint_id):
        earned.append("streak_5")

    return earned


async def badges_for(user_id: PydanticObjectId) -> list[dict]:
    rows = await UserBadge.find(UserBadge.user_id == user_id).sort(-UserBadge.created_at).to_list()
    return [
        {
            "code": row.code,
            "name": BADGES.get(row.code, {}).get("name", row.code),
            "description": BADGES.get(row.code, {}).get("description", ""),
            "tier": BADGES.get(row.code, {}).get("tier", "bronze"),
            "earned_at": row.created_at,
        }
        for row in rows
        if row.code in BADGES
    ]


# --------------------------------------------------------------------------
# Recap
# --------------------------------------------------------------------------
async def team_stats(sprint: Sprint) -> dict:
    stories = await Story.find(Story.sprint_id == sprint.id).to_list()
    reviews = [
        r for s in stories for r in s.reviews if r.status == ReviewStatus.COMPLETED
    ]
    if not reviews:
        return {
            "reviews_completed": 0,
            "median_review_hours": None,
            "sla_hit_rate": 0.0,
            "breaches": 0,
            "rescues": 0,
        }

    cal = engine.calendar_for(sprint)
    durations = sorted(
        clock.working_seconds_between(r.started_at, r.completed_at, cal) / 3600
        for r in reviews
        if r.started_at and r.completed_at
    )
    on_time = sum(1 for r in reviews if r.breach_count == 0)
    return {
        "reviews_completed": len(reviews),
        "median_review_hours": round(durations[len(durations) // 2], 1) if durations else None,
        "sla_hit_rate": round(on_time / len(reviews), 3),
        "breaches": sum(r.breach_count for r in reviews),
        "rescues": sum(1 for r in reviews if r.was_rescue),
    }


async def carried_over(sprint: Sprint) -> list[Story]:
    """Reviews still in flight when the sprint closes.

    A review raised on the final Friday cannot breach until the sprint is
    over. Rather than let those vanish, the recap lists them and their points
    land in the sprint the work was committed to.
    """
    return await Story.find(
        Story.sprint_id == sprint.id,
        {
            "reviews.status": {
                "$in": [ReviewStatus.ACTIVE.value, ReviewStatus.ESCALATED.value]
            }
        },
    ).to_list()


async def build_recap(sprint: Sprint) -> dict:
    rows = await lb.standings_with_movement(sprint)
    champion = rows[0] if rows else None
    awards: list[dict] = []

    def add(code, title, row, value=None, detail=""):
        if row:
            awards.append(
                {"code": code, "title": title, "user": row["user"], "value": value, "detail": detail}
            )

    add("champion", "Sprint Champion", champion,
        champion["points"] if champion else None,
        f"{champion['points']} points" if champion else "")

    fastest = max(
        (r for r in rows if r["reviews_completed"]), key=lambda r: r["avg_speed_ratio"], default=None
    )
    add("fastest_draw", "Fastest Draw", fastest,
        fastest["avg_speed_ratio"] if fastest else None,
        f"{fastest['avg_speed_ratio'] * 100:.0f}% of each window left on average" if fastest else "")

    most = max(rows, key=lambda r: r["reviews_completed"], default=None)
    add("most_reviews", "Most Reviews", most if most and most["reviews_completed"] else None,
        most["reviews_completed"] if most else None,
        f"{most['reviews_completed']} reviews" if most else "")

    perfect = max(
        (r for r in rows if r["reviews_completed"] >= 3 and r["sla_hit_rate"] == 1.0),
        key=lambda r: r["reviews_completed"], default=None,
    )
    add("perfect_sla", "Perfect SLA", perfect, 1.0,
        f"{perfect['reviews_completed']} reviews, none late" if perfect else "")

    rescuer = max(rows, key=lambda r: r["rescues"], default=None)
    add("best_rescuer", "Best Rescuer", rescuer if rescuer and rescuer["rescues"] else None,
        rescuer["rescues"] if rescuer else None,
        f"{rescuer['rescues']} review(s) picked up" if rescuer else "")

    climber = max(rows, key=lambda r: r["movement"], default=None)
    add("comeback", "Comeback of the Sprint",
        climber if climber and climber["movement"] > 0 else None,
        climber["movement"] if climber else None,
        f"Up {climber['movement']} place(s)" if climber else "")

    stats = await team_stats(sprint)
    previous = await Sprint.find_one(
        Sprint.state == SprintState.CLOSED,
        Sprint.starts_at < (sprint.starts_at or clock.utcnow()),
        sort=[("starts_at", -1)],
    )
    comparison: dict = {}
    if previous:
        before = await team_stats(previous)
        comparison = {
            "previous_sprint": previous.name,
            "median_review_hours": {
                "now": stats["median_review_hours"], "before": before["median_review_hours"]
            },
            "sla_hit_rate": {"now": stats["sla_hit_rate"], "before": before["sla_hit_rate"]},
            "reviews_completed": {
                "now": stats["reviews_completed"], "before": before["reviews_completed"]
            },
        }

    return {
        "sprint": sprint,
        "champion": champion,
        "podium": rows[:3],
        "awards": awards,
        "team_stats": stats,
        "comparison": comparison,
        "carried_over": await carried_over(sprint),
    }