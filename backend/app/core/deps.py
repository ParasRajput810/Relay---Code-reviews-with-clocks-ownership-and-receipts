from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import Depends, HTTPException, Request, status

from app.core.security import decode_token
from app.models.entities import Role, Sprint, SprintState, User

UNAUTHORISED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Sign in with your Atlassian account to continue",
)


def _token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get("relay_access")


async def current_user(request: Request) -> User:
    raw = _token(request)
    if not raw:
        raise UNAUTHORISED
    payload = decode_token(raw)
    if not payload or payload.get("typ") != "access":
        raise UNAUTHORISED
    user = await User.get(PydanticObjectId(payload["sub"]))
    if user is None or not user.is_active:
        raise UNAUTHORISED
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This area is limited to sprint admins",
        )
    return user


async def active_sprint() -> Sprint | None:
    return await Sprint.find_one(Sprint.state == SprintState.ACTIVE)
