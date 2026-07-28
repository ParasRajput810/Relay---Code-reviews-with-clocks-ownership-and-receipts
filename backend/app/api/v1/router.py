from fastapi import APIRouter

from app.api.v1 import (
    admin,
    admin_sprints,
    auth,
    health,
    jira,
    me,
    reviews,
    sprints,
    stories,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(reviews.router)
api_router.include_router(stories.router)
api_router.include_router(sprints.router)
api_router.include_router(admin.router)
api_router.include_router(admin_sprints.router)
api_router.include_router(jira.router)