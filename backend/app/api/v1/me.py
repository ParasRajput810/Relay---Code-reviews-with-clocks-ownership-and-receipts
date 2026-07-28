from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.deps import active_sprint, current_user
from app.models.entities import Sprint, User
from app.services import leaderboard as lb
from app.services import presenter, recap

router = APIRouter(prefix="/me", tags=["me"])


class Prefs(BaseModel):
    accepts_reviews: bool | None = None
    max_concurrent_reviews: int | None = Field(default=None, ge=1, le=10)


@router.get("/stats")
async def stats(
    sprint: Sprint | None = Depends(active_sprint), user: User = Depends(current_user)
):
    return {
        **await lb.my_stats(user, sprint),
        "user": presenter.brief(user),
        "badges": await recap.badges_for(user.id),
    }


@router.patch("/preferences")
async def preferences(prefs: Prefs, user: User = Depends(current_user)):
    if prefs.accepts_reviews is not None:
        user.accepts_reviews = prefs.accepts_reviews
    if prefs.max_concurrent_reviews is not None:
        user.max_concurrent_reviews = prefs.max_concurrent_reviews
    await user.save()
    return {
        "accepts_reviews": user.accepts_reviews,
        "max_concurrent_reviews": user.max_concurrent_reviews,
    }