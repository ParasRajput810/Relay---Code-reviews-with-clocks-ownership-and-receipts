from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.core.deps import current_user
from app.models.entities import Sprint, Story, User
from app.services import presenter
from app.services import review_engine as engine

router = APIRouter(prefix="/stories", tags=["stories"])


@router.get("/{story_id}")
async def get_story(story_id: str, _: User = Depends(current_user)):
    story = await Story.get(PydanticObjectId(story_id))
    if story is None:
        raise HTTPException(status_code=404, detail="No story with that id")

    sprint = await Sprint.get(story.sprint_id) if story.sprint_id else None
    cal = engine.calendar_for(sprint)
    weights = engine.weights_for(sprint)
    users = await presenter.user_map(presenter.ids_in([story]))

    payload = presenter.story_out(story, cal, weights, users)
    payload["timeline"] = presenter.timeline_of(story, users)
    payload["sprint"] = {
        "id": str(sprint.id) if sprint else None,
        "name": sprint.name if sprint else None,
    }
    return payload
