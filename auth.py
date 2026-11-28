"""Authentication, session, and API token routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import AuthContext, get_current_auth, get_current_user, get_db_session
from app.config import get_settings
from app.errors import ApiError
from app.models import ApiToken, User, UserSession
from app.security import (
    LOCKOUT_THRESHOLD,
    clear_session_cookie,
    ensure_utc,
    generate_token,
    hash_password,
    hash_token,
    lockout_expiry,
    session_expiry,
    set_session_cookie,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterBody(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class TokenCreateBody(BaseModel):
    label: str = Field(min_length=1, max_length=100)


def _user_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterBody, response: Response, db: Session = Depends(get_db_session)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise ApiError(422, "invalid_email", "Please provide a valid email address.")
    if db.scalar(select(User.id).where(User.email == email)):
        raise ApiError(409, "email_exists", "An account with this email already exists.")

    user = User(email=email, name=body.name.strip(), role="student", password_hash=hash_password(body.password))
    db.add(user)
    db.flush()

    raw_tok = generate_token()
    csrf_tok = generate_token()
    sess = UserSession(
        token_hash=hash_token(raw_tok),
        user_id=user.id,
        csrf_token=csrf_tok,
        expires_at=session_expiry(),
    )
    db.add(sess)
    record_audit(db, actor=user, action="user_registered", entity="user", entity_id=user.id)
    db.commit()

    set_session_cookie(response, raw_tok, get_settings().cookie_secure)
    return {"user": _user_dict(user), "csrf_token": csrf_tok}


@router.post("/login")
def login(body: LoginBody, response: Response, db: Session = Depends(get_db_session)):
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    now = datetime.now(timezone.utc)

    if user and user.locked_until and ensure_utc(user.locked_until) > now:
        raise ApiError(
            423,
            "account_locked",
            "Account temporarily locked due to repeated failed login attempts. Try again later.",
            {"locked_until": ensure_utc(user.locked_until).isoformat()},
        )

    if not user or not verify_password(body.password, user.password_hash):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= LOCKOUT_THRESHOLD:
                user.locked_until = lockout_expiry()
                record_audit(
                    db,
                    actor=user,
                    action="account_locked",
                    entity="user",
                    entity_id=user.id,
                    detail={"failed_logins": user.failed_logins},
                )
            db.commit()
        raise ApiError(401, "invalid_credentials", "Invalid email or password.")

    user.failed_logins = 0
    user.locked_until = None

    raw_tok = generate_token()
    csrf_tok = generate_token()
    sess = UserSession(
        token_hash=hash_token(raw_tok),
        user_id=user.id,
        csrf_token=csrf_tok,
        expires_at=session_expiry(),
    )
    db.add(sess)
    record_audit(db, actor=user, action="user_login", entity="user", entity_id=user.id)
    db.commit()

    set_session_cookie(response, raw_tok, get_settings().cookie_secure)
    return {"user": _user_dict(user), "csrf_token": csrf_tok}


@router.post("/logout")
def logout(response: Response, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_db_session)):
    if auth.session:
        db.delete(auth.session)
        db.commit()
    clear_session_cookie(response, get_settings().cookie_secure)
    return {"ok": True}


@router.get("/me")
def me(auth: AuthContext = Depends(get_current_auth)):
    return {
        "user": _user_dict(auth.user),
        "csrf_token": auth.session.csrf_token if auth.session else None,
    }


@router.get("/tokens")
def list_api_tokens(user: User = Depends(get_current_user), db: Session = Depends(get_db_session)):
    rows = db.scalars(select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc())).all()
    return {
        "items": [
            {
                "id": t.id,
                "label": t.label,
                "created_at": t.created_at.isoformat(),
                "revoked_at": t.revoked_at.isoformat() if t.revoked_at else None,
            }
            for t in rows
        ]
    }


@router.post("/tokens", status_code=status.HTTP_201_CREATED)
def create_api_token(
    body: TokenCreateBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    raw_tok = f"nilaedu_{generate_token()}"
    tok = ApiToken(token_hash=hash_token(raw_tok), user_id=user.id, label=body.label.strip())
    db.add(tok)
    db.flush()
    record_audit(db, actor=user, action="api_token_created", entity="api_token", entity_id=tok.id)
    db.commit()
    return {"id": tok.id, "label": tok.label, "token": raw_tok}


@router.delete("/tokens/{token_id}")
def revoke_api_token(
    token_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    tok = db.get(ApiToken, token_id)
    if not tok or (tok.user_id != user.id and user.role != "admin"):
        raise ApiError(404, "not_found", "API token not found.")
    tok.revoked_at = datetime.now(timezone.utc)
    record_audit(db, actor=user, action="api_token_revoked", entity="api_token", entity_id=tok.id)
    db.commit()
    return {"ok": True}
