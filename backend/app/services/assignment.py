"""Reviewer selection.

Naive random reassignment fails in three specific ways, all of which the
team hit before this tool existed: it hands the review back to the author,
it dumps a fourth review on whoever is already drowning, and it ping-pongs
the same task between two people who are both on leave.

So selection is *weighted* random over a filtered pool, and after a
configurable number of hops the task stops circulating and lands in the
admin escalation queue where a human decides.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import StrEnum


class SkipReason(StrEnum):
    AUTHOR = "author"
    PREVIOUS_HOLDER = "previous_holder"
    ALREADY_BREACHED = "already_breached"
    AT_CAPACITY = "at_capacity"
    INACTIVE = "inactive"
    OPTED_OUT = "opted_out"


@dataclass(slots=True)
class Candidate:
    user_id: object
    display_name: str
    open_reviews: int = 0
    max_concurrent: int = 3
    is_active: bool = True
    accepts_reviews: bool = True


@dataclass(slots=True)
class Context:
    """Everything that constrains who may receive one review task."""

    author_id: object | None
    previous_holder_ids: set        # everyone who has held this task
    breached_holder_ids: set        # holders who let it lapse
    hop_count: int
    max_hops: int = 2


@dataclass(slots=True)
class Decision:
    assignee_id: object | None
    escalate: bool
    reason: str
    pool_size: int
    skipped: dict
    weights: dict

    def as_dict(self) -> dict:
        return {
            "assignee_id": self.assignee_id,
            "escalate": self.escalate,
            "reason": self.reason,
            "pool_size": self.pool_size,
            "skipped": {str(k): str(v) for k, v in self.skipped.items()},
            "weights": {str(k): round(v, 3) for k, v in self.weights.items()},
        }


def load_weight(candidate: Candidate) -> float:
    """Fewer open reviews means a larger slice of the wheel.

    Inverse-linear rather than inverse-square: we want to favour the idle
    reviewer, not guarantee them the task, or the same person picks up
    everything on a quiet Monday.
    """
    headroom = max(0, candidate.max_concurrent - candidate.open_reviews)
    return 1.0 + headroom


def select_reviewer(
    candidates: list[Candidate],
    ctx: Context,
    rng: random.Random | None = None,
) -> Decision:
    """Pick the next reviewer, or decide the task needs a human."""
    rng = rng or random.Random()
    skipped: dict = {}

    if ctx.hop_count >= ctx.max_hops:
        return Decision(
            assignee_id=None,
            escalate=True,
            reason=(
                f"Reassigned {ctx.hop_count} time(s) already - "
                "escalating instead of circulating further"
            ),
            pool_size=0,
            skipped={},
            weights={},
        )

    eligible: list[Candidate] = []
    for c in candidates:
        if not c.is_active:
            skipped[c.user_id] = SkipReason.INACTIVE
        elif not c.accepts_reviews:
            skipped[c.user_id] = SkipReason.OPTED_OUT
        elif ctx.author_id is not None and c.user_id == ctx.author_id:
            skipped[c.user_id] = SkipReason.AUTHOR
        elif c.user_id in ctx.breached_holder_ids:
            skipped[c.user_id] = SkipReason.ALREADY_BREACHED
        elif c.user_id in ctx.previous_holder_ids:
            skipped[c.user_id] = SkipReason.PREVIOUS_HOLDER
        elif c.open_reviews >= c.max_concurrent:
            skipped[c.user_id] = SkipReason.AT_CAPACITY
        else:
            eligible.append(c)

    # Relief valve: if capacity is the only thing blocking everyone, the
    # review still has to go somewhere. Better an overloaded reviewer than a
    # silently stalled story.
    if not eligible:
        relaxed = [
            c
            for c in candidates
            if skipped.get(c.user_id) is SkipReason.AT_CAPACITY
        ]
        if relaxed:
            eligible = relaxed
            for c in relaxed:
                skipped.pop(c.user_id, None)

    if not eligible:
        return Decision(
            assignee_id=None,
            escalate=True,
            reason="No eligible reviewer left in the sprint roster",
            pool_size=0,
            skipped=skipped,
            weights={},
        )

    weights = {c.user_id: load_weight(c) for c in eligible}
    chosen = rng.choices(eligible, weights=[weights[c.user_id] for c in eligible], k=1)[0]

    return Decision(
        assignee_id=chosen.user_id,
        escalate=False,
        reason=(
            f"Selected from {len(eligible)} eligible reviewer(s), "
            f"weighted by current load ({chosen.open_reviews} open)"
        ),
        pool_size=len(eligible),
        skipped=skipped,
        weights=weights,
    )
