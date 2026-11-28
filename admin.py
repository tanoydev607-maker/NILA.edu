"""Admin user management and audit log routes."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import get_db_session, require_role
from app.errors import ApiError
from app.models import AuditLog, User

router = APIRouter(prefix="/api/admin", tags=["admin"])


class RoleUpdateBody(BaseModel):
    role: Literal["admin", "instructor", "student"]


@router.get("/users")
def list_users(
    q: Optional[str] = Query(default=None),
    role: Optional[str] = Query(default=None),
    sort: Literal["name", "email", "role", "created_at"] = Query(default="created_at"),
    order: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db_session),
):
    stmt = select(User)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(pat), User.email.ilike(pat)))
    if role:
        stmt = stmt.where(User.role == role)
    col = {"name": User.name, "email": User.email, "role": User.role, "created_at": User.created_at}[sort]
    stmt = stmt.order_by(asc(col) if order == "asc" else desc(col))

    total = len(db.scalars(stmt).all())
    rows = db.scalars(stmt.offset(offset).limit(limit)).all()
    return {
        "items": [
            {
                "id": u.id,
                "email": u.email,
                "name": u.name,
                "role": u.role,
                "failed_logins": u.failed_logins,
                "locked_until": u.locked_until.isoformat() if u.locked_until else None,
                "created_at": u.created_at.isoformat(),
            }
            for u in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.patch("/users/{user_id}/role")
def update_user_role(
    user_id: int,
    body: RoleUpdateBody,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db_session),
):
    target = db.get(User, user_id)
    if not target:
        raise ApiError(404, "not_found", "User not found.")
    old_role = target.role
    target.role = body.role
    record_audit(
        db,
        actor=admin,
        action="user_role_changed",
        entity="user",
        entity_id=target.id,
        detail={"old_role": old_role, "new_role": body.role},
    )
    db.commit()
    return {"id": target.id, "email": target.email, "role": target.role}


@router.get("/audit-logs")
def list_audit_logs(
    q: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db_session),
):
    stmt = select(AuditLog)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(AuditLog.actor_email.ilike(pat), AuditLog.action.ilike(pat), AuditLog.entity.ilike(pat)))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.order_by(desc(AuditLog.at), desc(AuditLog.id))
    total = len(db.scalars(stmt).all())
    rows = db.scalars(stmt.offset(offset).limit(limit)).all()
    return {
        "items": [
            {
                "id": r.id,
                "actor_email": r.actor_email,
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "detail": r.detail_json,
                "at": r.at.isoformat(),
            }
            for r in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
