import re
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Actor, current_actor
from app.api.schemas import ActorResponse, LoginRequest, MemberCreate, MemberResponse, PasswordChange, RegisterRequest, TokenResponse
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import AuditEvent, Membership, Organization, User
from app.db.session import get_db
from app.domain.workflow import ADMIN_ROLES, Role

router = APIRouter(prefix="/auth", tags=["authentication"])


def _admin(actor: Actor) -> None:
    if actor.role not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Organization owner or admin permission required")


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(payload: RegisterRequest, response: Response, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    email = str(payload.email).lower()
    org = Organization(name=payload.organization_name.strip(), slug=payload.organization_slug.lower())
    user = User(email=email, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password))
    db.add_all([org, user])
    try:
        await db.flush()
        membership = Membership(organization_id=org.id, user_id=user.id, role=Role.OWNER)
        db.add(membership)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email or organization slug is already registered")
    token = create_access_token(user.id, org.id)
    response.set_cookie("access_token", token, httponly=True, secure=settings.app_env.lower() == "production",
                        samesite="lax", max_age=3600, path=settings.api_prefix)
    return TokenResponse(access_token=token, organization_id=org.id, role=Role.OWNER)


@router.post("/token", response_model=TokenResponse)
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    result = await db.execute(select(User).where(User.email == str(payload.email).lower(), User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect", headers={"WWW-Authenticate": "Bearer"})
    query = select(Membership).join(Organization).where(Membership.user_id == user.id, Organization.is_active.is_(True))
    if payload.organization_id:
        query = query.where(Membership.organization_id == payload.organization_id)
    memberships = list((await db.execute(query)).scalars().all())
    if not memberships:
        raise HTTPException(status_code=401, detail="No active organization membership found")
    if len(memberships) > 1:
        raise HTTPException(status_code=409, detail={"code": "ORGANIZATION_REQUIRED", "organization_ids": [str(m.organization_id) for m in memberships]})
    membership = memberships[0]
    token = create_access_token(user.id, membership.organization_id)
    response.set_cookie("access_token", token, httponly=True, secure=settings.app_env.lower() == "production",
                        samesite="lax", max_age=3600, path=settings.api_prefix)
    return TokenResponse(access_token=token, organization_id=membership.organization_id, role=Role(membership.role))


@router.post("/logout", status_code=204)
async def logout(response: Response) -> Response:
    response.delete_cookie("access_token", path=settings.api_prefix, httponly=True,
                           secure=settings.app_env.lower() == "production", samesite="lax")
    response.status_code = 204
    return response


@router.get("/me", response_model=ActorResponse)
async def me(actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> ActorResponse:
    result = await db.execute(
        select(User, Organization).join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(User.id == actor.user_id, Membership.organization_id == actor.organization_id,
               Organization.id == actor.organization_id)
    )
    user, organization = result.one()
    return ActorResponse(user_id=user.id, organization_id=organization.id, organization_name=organization.name,
                         email=user.email, full_name=user.full_name, role=actor.role,
                         must_change_password=user.must_change_password)


@router.get("/members", response_model=list[MemberResponse])
async def list_members(actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> list[MemberResponse]:
    _admin(actor)
    result = await db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == actor.organization_id).order_by(User.full_name))
    return [MemberResponse(user_id=user.id, full_name=user.full_name, email=user.email,
                           role=Role(membership.role), must_change_password=user.must_change_password)
            for user, membership in result]


@router.post("/members", response_model=MemberResponse, status_code=201)
async def create_member(payload: MemberCreate, actor: Actor = Depends(current_actor),
                        db: AsyncSession = Depends(get_db)) -> MemberResponse:
    _admin(actor)
    if payload.role == Role.OWNER:
        raise HTTPException(status_code=422, detail="An owner role cannot be assigned through member creation")
    if actor.role == Role.ADMIN and payload.role == Role.ADMIN:
        raise HTTPException(status_code=403, detail="Only an owner may add organization admins")
    email = str(payload.email).lower()
    user = (await db.execute(select(User).where(User.email == email).with_for_update())).scalar_one_or_none()
    if user is None:
        if payload.initial_password is None:
            raise HTTPException(status_code=422, detail="Initial password is required for a new user")
        user = User(email=email, full_name=payload.full_name.strip(),
                    password_hash=hash_password(payload.initial_password), must_change_password=True)
        db.add(user)
        await db.flush()
    else:
        existing = (await db.execute(select(Membership).where(Membership.organization_id == actor.organization_id,
            Membership.user_id == user.id))).scalar_one_or_none()
        if existing:
            raise HTTPException(status_code=409, detail="User is already a member of this organization")
        if user.is_active is False:
            raise HTTPException(status_code=409, detail="User account is disabled")
    membership = Membership(organization_id=actor.organization_id, user_id=user.id, role=payload.role)
    db.add(membership)
    await db.flush()
    db.add(AuditEvent(organization_id=actor.organization_id, actor_user_id=actor.user_id,
        entity_type="MEMBERSHIP", entity_id=membership.id, action="MEMBER_ADDED",
        changes={"role": payload.role, "email": email}))
    await db.commit()
    return MemberResponse(user_id=user.id, full_name=user.full_name, email=user.email,
                          role=Role(membership.role), must_change_password=user.must_change_password)


@router.post("/change-password", status_code=204)
async def change_password(payload: PasswordChange, actor: Actor = Depends(current_actor),
                          db: AsyncSession = Depends(get_db)) -> Response:
    user = (await db.execute(select(User).where(User.id == actor.user_id).with_for_update())).scalar_one()
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=422, detail="New password must differ from current password")
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    db.add(AuditEvent(organization_id=actor.organization_id, actor_user_id=actor.user_id,
        entity_type="USER", entity_id=user.id, action="PASSWORD_CHANGED", changes={}))
    await db.commit()
    return Response(status_code=204)

