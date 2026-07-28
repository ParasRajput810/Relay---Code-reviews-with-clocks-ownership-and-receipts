"""Scoring engine.

A leaderboard number nobody can explain reads as rigged, and a rigged
leaderboard gets ignored. So this module never returns a bare integer - it
returns a `ScoreReceipt` itemising every factor's contribution, and the UI
renders that receipt on every completed review.

Factors, in the order they appear on the receipt:

1. Speed      - how much of the SLA window was left, in *counted* hours.
                Weekend time neither helps nor hurts.
2. On time    - a flat bonus for landing inside the window.
3. Depth      - comments and change requests, saturating, scaled to PR size.
                Blocks farming points with empty approvals.
4. Complexity - a multiplier from diff size and files touched, so a 900-line
                review outscores three one-liners.
5. Slot       - PR Review 1 is the deep first pass and is weighted above
                PR Review 2, the lighter confirmation.
6. Rescue     - flat bonus for voluntarily taking a breached review.
7. Breach     - flat deduction from the reviewer who let the window lapse.

Weights live in `ScoringWeights` and are editable by admins at runtime, so
the team can tune the game without a deploy.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

BASE_POINTS = 100.0


@dataclass(slots=True)
class ScoringWeights:
    """Admin-tunable knobs. Persisted per sprint; defaults are the house rules."""

    # Depth outweighs raw speed deliberately. Weighted the other way, the
    # optimal strategy is to approve everything on sight, which is the exact
    # behaviour this tool exists to discourage.
    speed: float = 0.35
    on_time: float = 0.25
    depth: float = 0.40

    slot_weight_review_1: float = 1.00
    slot_weight_review_2: float = 0.60

    complexity_floor: float = 0.70
    complexity_ceiling: float = 2.20

    rescue_bonus: float = 40.0
    breach_penalty: float = 20.0

    # A non-trivial PR approved with no comments at all keeps only this
    # fraction of its score.
    empty_approval_multiplier: float = 0.50
    empty_approval_min_lines: int = 50

    # A PR this size is expected to attract `depth_target_comments` remarks.
    depth_reference_lines: int = 200
    depth_target_comments: float = 3.0

    @classmethod
    def from_mapping(cls, data: dict | None) -> ScoringWeights:
        if not data:
            return cls()
        known = set(cls.__slots__)
        return cls(**{k: v for k, v in data.items() if k in known})

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(slots=True)
class ReviewFacts:
    """The observable inputs to a score. Everything else is derived."""

    sla_hours: int
    elapsed_seconds: int            # counted SLA seconds only
    breached: bool
    slot: int                       # 1 or 2
    lines_changed: int = 0
    files_changed: int = 0
    comments_left: int = 0
    change_requests: int = 0
    was_rescue: bool = False        # reviewer volunteered after another's breach


@dataclass(slots=True)
class ReceiptLine:
    key: str
    label: str
    detail: str
    points: float          # additive contribution, already multiplied
    multiplier: float | None = None

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "detail": self.detail,
            "points": round(self.points, 1),
            "multiplier": round(self.multiplier, 2) if self.multiplier else None,
        }


@dataclass(slots=True)
class ScoreReceipt:
    total: int
    lines: list[ReceiptLine] = field(default_factory=list)
    complexity_multiplier: float = 1.0
    slot_multiplier: float = 1.0
    speed_ratio: float = 0.0
    depth_ratio: float = 0.0

    def as_dict(self) -> dict:
        return {
            "total": self.total,
            "lines": [line.as_dict() for line in self.lines],
            "complexity_multiplier": round(self.complexity_multiplier, 2),
            "slot_multiplier": round(self.slot_multiplier, 2),
            "speed_ratio": round(self.speed_ratio, 3),
            "depth_ratio": round(self.depth_ratio, 3),
        }


def complexity_multiplier(
    lines_changed: int, files_changed: int, w: ScoringWeights
) -> float:
    """Log-scaled so huge PRs are rewarded without becoming worth 10x."""
    lines = max(0, lines_changed)
    files = max(0, files_changed)
    raw = 0.70 + 0.62 * math.log10(1 + lines / 40) + 0.10 * math.log10(1 + files)
    return round(max(w.complexity_floor, min(w.complexity_ceiling, raw)), 3)


def depth_ratio(facts: ReviewFacts, w: ScoringWeights) -> float:
    """Saturating quality signal, scaled to the size of the diff.

    A change request counts double a comment: asking for changes is the
    strongest evidence the reviewer actually read the code. The target
    scales with PR size, so a one-line fix does not need three comments to
    score full depth.
    """
    size_factor = max(0.5, min(3.0, (facts.lines_changed or 1) / w.depth_reference_lines))
    target = max(1.0, w.depth_target_comments * size_factor)
    signal = facts.comments_left + 2 * facts.change_requests
    return round(min(1.0, signal / target), 4)


def speed_ratio(facts: ReviewFacts) -> float:
    """Fraction of the SLA window still unspent when the review landed."""
    window = facts.sla_hours * 3600
    if window <= 0:
        return 0.0
    return round(max(0.0, min(1.0, 1 - facts.elapsed_seconds / window)), 4)


def score_review(facts: ReviewFacts, w: ScoringWeights | None = None) -> ScoreReceipt:
    """Produce the points and the receipt that justifies them."""
    w = w or ScoringWeights()

    sr = speed_ratio(facts)
    dr = depth_ratio(facts, w)
    cx = complexity_multiplier(facts.lines_changed, facts.files_changed, w)
    slot_mult = w.slot_weight_review_1 if facts.slot == 1 else w.slot_weight_review_2
    scale = cx * slot_mult

    lines: list[ReceiptLine] = []

    speed_pts = BASE_POINTS * w.speed * sr * scale
    hours_left = max(0.0, facts.sla_hours - facts.elapsed_seconds / 3600)
    lines.append(
        ReceiptLine(
            key="speed",
            label="Speed",
            detail=f"{hours_left:.1f}h of the {facts.sla_hours}h window left",
            points=speed_pts,
        )
    )

    on_time_pts = 0.0 if facts.breached else BASE_POINTS * w.on_time * scale
    lines.append(
        ReceiptLine(
            key="on_time",
            label="On time",
            detail="Missed the window" if facts.breached else "Landed inside the window",
            points=on_time_pts,
        )
    )

    depth_pts = BASE_POINTS * w.depth * dr * scale
    lines.append(
        ReceiptLine(
            key="depth",
            label="Depth",
            detail=(
                f"{facts.comments_left} comment(s), "
                f"{facts.change_requests} change request(s)"
            ),
            points=depth_pts,
        )
    )

    lines.append(
        ReceiptLine(
            key="complexity",
            label="PR size",
            detail=f"{facts.lines_changed} lines across {facts.files_changed} file(s)",
            points=0.0,
            multiplier=cx,
        )
    )

    lines.append(
        ReceiptLine(
            key="slot",
            label=f"PR Review {facts.slot}",
            detail=(
                "Deep first pass" if facts.slot == 1 else "Confirmation pass"
            ),
            points=0.0,
            multiplier=slot_mult,
        )
    )

    # Rubber-stamp gate: a substantial PR waved through without a single
    # remark is not a review, whatever Bitbucket recorded.
    empty_approval = (
        facts.comments_left == 0
        and facts.change_requests == 0
        and facts.lines_changed >= w.empty_approval_min_lines
    )
    if empty_approval:
        forfeited = -(speed_pts + on_time_pts + depth_pts) * (
            1 - w.empty_approval_multiplier
        )
        lines.append(
            ReceiptLine(
                key="empty_approval",
                label="Approved without comment",
                detail=(
                    f"{facts.lines_changed} lines approved with no remarks - "
                    "half credit"
                ),
                points=forfeited,
                multiplier=w.empty_approval_multiplier,
            )
        )

    if facts.was_rescue:
        lines.append(
            ReceiptLine(
                key="rescue",
                label="Rescue",
                detail="Picked up a review someone else let lapse",
                points=w.rescue_bonus,
            )
        )

    if facts.breached:
        lines.append(
            ReceiptLine(
                key="breach",
                label="Breach",
                detail="The window closed before this review landed",
                points=-w.breach_penalty,
            )
        )

    total = sum(line.points for line in lines)

    return ScoreReceipt(
        total=int(round(max(0.0, total))),
        lines=lines,
        complexity_multiplier=cx,
        slot_multiplier=slot_mult,
        speed_ratio=sr,
        depth_ratio=dr,
    )


def potential_points(
    sla_hours: int, slot: int, lines_changed: int, files_changed: int,
    w: ScoringWeights | None = None,
) -> int:
    """Best-case score, shown on the points chip *before* a review is done.

    People should be able to choose which review to pick up knowing what it
    is worth, so this assumes an immediate, thorough review.
    """
    w = w or ScoringWeights()
    return score_review(
        ReviewFacts(
            sla_hours=sla_hours,
            elapsed_seconds=0,
            breached=False,
            slot=slot,
            lines_changed=lines_changed,
            files_changed=files_changed,
            comments_left=99,
            change_requests=99,
        ),
        w,
    ).total
