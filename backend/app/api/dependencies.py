from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Cookie, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import Membership, Organization, User
from app.db.session import get_db
from app.domain.workflow import Role

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Actor:
    user_id: UUID
    organization_id: UUID
    role: Role
    email: str


async def current_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    access_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> Actor:
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing access token", headers={"WWW-Authenticate": "Bearer"})
    token = credentials.credentials if credentials else access_token
    if token is None:
        raise unauthorized
    try:
        claims = jwt.decode(token, settings.jwt_signing_key, algorithms=["HS256"])
        if claims.get("type") != "access":
            raise unauthorized
        user_id = UUID(claims["sub"])
        organization_id = UUID(claims["org"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    result = await db.execute(
        select(User, Organization, Membership)
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(User.id == user_id, Organization.id == organization_id, User.is_active.is_(True), Organization.is_active.is_(True))
    )
    row = result.one_or_none()
    if row is None:
        raise unauthorized
    user, organization, membership = row
    return Actor(user_id=user.id, organization_id=organization.id, role=Role(membership.role), email=user.email)

