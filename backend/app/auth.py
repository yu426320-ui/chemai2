import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select

from . import database
from .database import classes, users

passwords = PasswordHash.recommended()
# 未知账号也执行一次同成本的密码校验。
_dummy_hash = passwords.hash(os.urandom(32).hex())
TokenType = Literal["access", "refresh"]


def signing_key():
    key = os.environ.get("CHEMAI_JWT_SECRET", "").encode()
    if len(key) < 32:
        raise RuntimeError("CHEMAI_JWT_SECRET 至少需要 32 个随机字节")
    return key


def issue_token(user, purpose: TokenType):
    lifetime = timedelta(minutes=15) if purpose == "access" else timedelta(days=7)
    return jwt.encode({
        "jti": secrets.token_hex(16), "sub": str(user.id), "auth_version": user.auth_version,
        "token_type": purpose, "exp": datetime.now(UTC) + lifetime,
    }, signing_key(), algorithm="HS256")


def read_token(token: str, purpose: TokenType):
    try:
        claims = jwt.decode(token, signing_key(), algorithms=["HS256"], options={
            "require": ["sub", "exp", "token_type", "auth_version"],
        })
        subject = claims["sub"]
        version = claims["auth_version"]
        if (claims["token_type"] != purpose or type(version) is not int
                or type(claims["exp"]) is not int or not subject.isdecimal()
                or not 0 < int(subject) <= 2**63 - 1):
            raise HTTPException(401, "未授权")
        return int(subject), version
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise HTTPException(401, "未授权") from None


def authenticate(username, password):
    with database.engine.connect() as conn:
        user = conn.execute(select(users).where(users.c.username == username)).first()
    valid = passwords.verify(password, user.password_hash if user else _dummy_hash)
    if not user or not valid or not user.is_active:
        raise HTTPException(401, "未授权")
    return user


def user_profile(user):
    return {"id": user.id, "name": user.name, "role": user.role}


def access_data(user):
    return {
        "access_token": issue_token(user, "access"),
        "user": user_profile(user),
    }


bearer = HTTPBearer(auto_error=False)


def verified_user(credentials, purpose: TokenType):
    if credentials is None:
        raise HTTPException(401, "未授权")
    user_id, version = read_token(credentials.credentials, purpose)
    with database.engine.connect() as conn:
        user = conn.execute(select(users).where(
            users.c.id == user_id, users.c.is_active, users.c.auth_version == version,
        )).first()
    if not user:
        raise HTTPException(401, "未授权")
    return user


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    return verified_user(credentials, "access")


def get_refresh_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    return verified_user(credentials, "refresh")


def require_role(user, role):
    if user.role not in (role, "admin"):
        raise HTTPException(403, "无权执行此操作")


def require_owner(user, created_by):
    require_role(user, "teacher")
    if user.role != "admin" and user.id != created_by:
        raise HTTPException(403, "不是这道题的创建者")


def require_self(user, student_id):
    require_role(user, "student")
    if user.role != "admin" and user.id != student_id:
        raise HTTPException(403, "只能访问本人数据")


def visible_classes(user):
    require_role(user, "teacher")
    query = select(classes)
    if user.role == "teacher":
        query = query.where(classes.c.teacher_id == user.id)
    return query


def require_class(user, class_id):
    query = visible_classes(user).where(classes.c.id == class_id)
    with database.engine.connect() as conn:
        if conn.scalar(query) is None:
            raise HTTPException(403, "无权访问该班级")
