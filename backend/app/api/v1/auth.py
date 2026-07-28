from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.config import ACCESS_TTL_MINUTES, REFRESH_TTL_DAYS, settings
from app.core.deps import current_user
from app.core.security import create_token, decode_token, encrypt
from app.integrations import atlassian
from app.integrations import bitbucket as bb
from app.models.entities import AtlassianTokens, Role, User, utcnow
from beanie import PydanticObjectId

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger(__name__)

STATE_COOKIE = "relay_oauth_state"
BB_STATE_COOKIE = "relay_bb_state"


def _set_session(response: Response, user: User) -> None:
    for name, value, age in (
        ("relay_access", create_token(str(user.id), "access", {"role": str(user.role)}),
         ACCESS_TTL_MINUTES * 60),
        ("relay_refresh", create_token(str(user.id), "refresh"), REFRESH_TTL_DAYS * 86400),
    ):
        response.set_cookie(
            name, value, httponly=True, max_age=age,
            samesite="lax", secure=settings.secure_cookies, path="/",
        )


@router.get("/login")
async def login(reconnect: bool = False):
    if not settings.ATLASSIAN_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Atlassian sign-in is not configured on this server",
        )
    url, state = atlassian.build_authorize_url(force_consent=reconnect)
    redirect = RedirectResponse(url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    redirect.set_cookie(
        STATE_COOKIE, state, httponly=True, max_age=600,
        samesite="lax", secure=settings.secure_cookies, path="/",
    )
    return redirect


@router.get("/callback")
async def callback(request: Request, code: str, state: str = ""):
    if request.cookies.get(STATE_COOKIE) != state:
        raise HTTPException(status_code=400, detail="Sign-in link expired. Try again.")

    payload = await atlassian.exchange_code(code)
    access = payload["access_token"]
    profile = await atlassian.fetch_profile(access)
    cloud_id = await atlassian.fetch_cloud_id(access)

    account_id = profile.get("account_id")
    email = (profile.get("email") or "").strip().lower() or None
    user = await User.find_one(User.atlassian_account_id == account_id)

    if user is None and email:
        pending = await User.find_one(
            User.email == email,
            {"atlassian_account_id": {"$regex": "^pending:"}},
        )
        if pending is not None:
            pending.atlassian_account_id = account_id
            user = pending

    if user is None:
        first = await User.find_all().count() == 0
        user = User(
            atlassian_account_id=account_id,
            display_name=profile.get("name") or profile.get("nickname") or "Unknown",
            email=profile.get("email"),
            avatar_url=profile.get("picture"),
            role=Role.ADMIN if first else Role.MEMBER,
        )
        await user.insert()
    else:
        user.display_name = profile.get("name") or user.display_name
        user.avatar_url = profile.get("picture") or user.avatar_url
        user.email = profile.get("email") or user.email

    user.tokens = AtlassianTokens(
        access=encrypt(access),
        refresh=encrypt(payload.get("refresh_token", "")),
        expires_at=atlassian.expiry_from(payload),
        cloud_id=cloud_id,
        scopes=payload.get("scope"),
    )
    user.last_login_at = utcnow()
    await user.save()

    redirect = RedirectResponse(f"{settings.PUBLIC_URL}/")
    redirect.delete_cookie(STATE_COOKIE, path="/")
    _set_session(redirect, user)
    return redirect


@router.post("/refresh")
async def refresh_session(request: Request, response: Response):
    token = request.cookies.get("relay_refresh")
    payload = decode_token(token) if token else None
    if not payload or payload.get("typ") != "refresh":
        raise HTTPException(status_code=401, detail="Session expired. Sign in again.")
    user = await User.get(PydanticObjectId(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Session expired. Sign in again.")
    _set_session(response, user)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("relay_access", path="/")
    response.delete_cookie("relay_refresh", path="/")
    return {"signed_out": True}


@router.get("/session")
async def session(user: User = Depends(current_user)):
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "email": user.email,
        "avatar_url": user.avatar_url,
        "role": str(user.role),
        "is_active": user.is_active,
        "accepts_reviews": user.accepts_reviews,
        "max_concurrent_reviews": user.max_concurrent_reviews,
    }

@router.get("/bitbucket/login")
async def bitbucket_login(user: User = Depends(current_user)):
    if not settings.bitbucket_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Bitbucket is not set up on this server. An admin needs to add "
                "BITBUCKET_WORKSPACE, BITBUCKET_CLIENT_ID and "
                "BITBUCKET_CLIENT_SECRET."
            ),
        )
    url, state = bb.build_authorize_url()
    redirect = RedirectResponse(url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    redirect.set_cookie(
        BB_STATE_COOKIE, state, httponly=True, max_age=600,
        samesite="lax", secure=settings.secure_cookies, path="/",
    )
    return redirect


@router.get("/bitbucket/callback")
async def bitbucket_callback(
    request: Request, code: str, state: str = "", user: User = Depends(current_user)
):
    if request.cookies.get(BB_STATE_COOKIE) != state:
        raise HTTPException(status_code=400, detail="Connection link expired. Try again.")

    payload = await bb.exchange_code(code)
    await bb.store_tokens(user, payload)

    redirect = RedirectResponse(f"{settings.PUBLIC_URL}/admin/jira")
    redirect.delete_cookie(BB_STATE_COOKIE, path="/")
    return redirect


@router.post("/bitbucket/disconnect")
async def bitbucket_disconnect(user: User = Depends(current_user)):
    user.bitbucket = None
    await user.save()
    return {"disconnected": True}


@router.get("/bitbucket/status")
async def bitbucket_status(user: User = Depends(current_user)):
    return {
        "available": settings.bitbucket_configured,
        "connected": bb.is_connected(user),
        "username": user.bitbucket.username if user.bitbucket else None,
        "workspace": settings.BITBUCKET_WORKSPACE or None,
    }