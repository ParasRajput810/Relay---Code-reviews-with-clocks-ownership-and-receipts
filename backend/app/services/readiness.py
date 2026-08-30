from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

REVIEW_RE = re.compile(r"\bpr\s*[-_ ]?\s*review\b|\bcode\s*review\b", re.IGNORECASE)

USER_TESTING_RE = re.compile(
    r"\buser\s*test|\buat\b|\bacceptance\s*test|\bqa\s*test|\bsmoke\s*test"
    r"|\bregression\s*test|\bmanual\s*test",
    re.IGNORECASE,
)

DONE_NAMES = {
    "done", "closed", "resolved", "complete", "completed", "finished",
    "merged", "deployed", "released", "verified", "accepted", "approved",
}
DONE_CATEGORIES = {"done"}

READY_STATUS_RE = re.compile(
    r"\bpr\s*review\b|\bcode\s*review\b|\bready\s*for\s*review\b|\bin\s*review\b"
    r"|\breview\s*needed\b|\bawaiting\s*review\b|\bneeds\s*review\b"
    r"|\bpeer\s*review\b",
    re.IGNORECASE,
)

PAST_REVIEW_RE = re.compile(
    r"\buser\s*test|\buat\b|\bqa\b|\bready\s*for\s*(qa|release|deploy)"
    r"|\bdone\b|\bclosed\b|\bdeployed\b|\breleased\b",
    re.IGNORECASE,
)


class SubTaskKind(StrEnum):
    WORK = "work"
    REVIEW = "review"
    USER_TESTING = "user_testing"


def classify(summary: str) -> SubTaskKind:
    text = summary or ""
    if REVIEW_RE.search(text):
        return SubTaskKind.REVIEW
    if USER_TESTING_RE.search(text):
        return SubTaskKind.USER_TESTING
    return SubTaskKind.WORK


def review_slot(summary: str) -> int | None:
    if not REVIEW_RE.search(summary or ""):
        return None
    match = re.search(r"\bpr\s*[-_ ]?\s*review\b\D{0,4}(\d+)", summary, re.IGNORECASE)
    if match:
        try:
            n = int(match.group(1))
            return n if 1 <= n <= 2 else None
        except ValueError:
            return None
    return 1


def is_done(fields: dict) -> bool:
    
    status = fields.get("status") or {}
    category = ((status.get("statusCategory") or {}).get("key") or "").lower()
    if category in DONE_CATEGORIES:
        return True
    name = (status.get("name") or "").strip().lower()
    return name in DONE_NAMES


def status_name(fields: dict) -> str:
    return ((fields.get("status") or {}).get("name") or "").strip()


@dataclass(slots=True)
class Readiness:
    ready: bool
    reason: str
    signal: str                  
    outstanding_work: list[str]  
    confidence: str              

    def as_dict(self) -> dict:
        return {
            "ready": self.ready,
            "reason": self.reason,
            "signal": self.signal,
            "outstanding_work": self.outstanding_work,
            "confidence": self.confidence,
        }


def assess(
    *,
    subtasks: list[dict],
    story_status: str = "",
    has_pr: bool = False,
) -> Readiness:

    classified = [
        {**task, "kind": classify(task.get("summary", ""))} for task in subtasks
    ]
    work = [t for t in classified if t["kind"] == SubTaskKind.WORK]
    reviews = [t for t in classified if t["kind"] == SubTaskKind.REVIEW]
    outstanding = [t["summary"] for t in work if not t.get("done")]

    if not reviews:
        return Readiness(
            ready=False,
            reason="No PR Review sub-task on this story",
            signal="no_review_task",
            outstanding_work=outstanding,
            confidence="certain",
        )

    if any(t.get("done") for t in reviews):
        return Readiness(
            ready=True,
            reason="A PR Review sub-task is already marked done in Jira",
            signal="review_done",
            outstanding_work=outstanding,
            confidence="certain",
        )

    if has_pr:
        return Readiness(
            ready=True,
            reason="A pull request is open, so the work is written",
            signal="pull_request",
            outstanding_work=outstanding,
            confidence="certain",
        )

    if story_status and READY_STATUS_RE.search(story_status):
        return Readiness(
            ready=True,
            reason=f'Story status is "{story_status}"',
            signal="story_status",
            outstanding_work=outstanding,
            confidence="certain",
        )

    if story_status and PAST_REVIEW_RE.search(story_status):
        return Readiness(
            ready=True,
            reason=f'Story status "{story_status}" is past the review stage',
            signal="past_review_status",
            outstanding_work=outstanding,
            confidence="likely",
        )

    if work and not outstanding:
        names = ", ".join(t["summary"] for t in work[:4])
        return Readiness(
            ready=True,
            reason=f"All work sub-tasks are done ({names})",
            signal="all_work_done",
            outstanding_work=[],
            confidence="certain",
        )

    if not work:
        return Readiness(
            ready=True,
            reason="This story has no work sub-tasks to wait on",
            signal="no_work_tasks",
            outstanding_work=[],
            confidence="likely",
        )

    return Readiness(
        ready=False,
        reason=f"Still in progress: {', '.join(outstanding[:4])}",
        signal="work_outstanding",
        outstanding_work=outstanding,
        confidence="certain",
    )


def needs_pull_request(
    *, subtasks: list[dict], has_pr: bool, story_status: str = ""
) -> tuple[bool, str]:
    if has_pr:
        return False, "A pull request is already linked"

    readiness = assess(subtasks=subtasks, story_status=story_status, has_pr=False)
    if readiness.signal == "no_review_task":
        return False, "No PR Review sub-task, so no review is expected"

    if readiness.ready:
        return True, (
            "The work is done but no pull request is linked. "
            "Raise one with the Jira key in the branch name."
        )
    return False, readiness.reason