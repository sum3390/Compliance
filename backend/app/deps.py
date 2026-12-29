from __future__ import annotations

from dataclasses import dataclass
from typing import Set

from fastapi import Header, HTTPException, status

from app.models import UserRole


@dataclass(frozen=True)
class ActorContext:
    username: str
    role: UserRole


EDIT_ROLES: Set[UserRole] = {UserRole.ADMIN, UserRole.DEPOT_USER}
VIEW_ROLES: Set[UserRole] = {
    UserRole.ADMIN,
    UserRole.DEPOT_USER,
    UserRole.PROJECT_MANAGER,
    UserRole.MANAGEMENT,
}


def get_current_actor(
    x_user_name: str = Header(default="Depot Operator"),
    x_user_role: str = Header(default=UserRole.ADMIN.value),
) -> ActorContext:
    try:
        role = UserRole(x_user_role)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Invalid portal role: {x_user_role}",
        ) from exc

    username = x_user_name.strip() or role.value
    return ActorContext(username=username, role=role)


def require_edit_permission(actor: ActorContext) -> None:
    if actor.role not in EDIT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{actor.role.value}' has read-only access and cannot modify statutory documents.",
        )


def require_admin_permission(actor: ActorContext) -> None:
    if actor.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin role can execute this administrative action.",
        )
