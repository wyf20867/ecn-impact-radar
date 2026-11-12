# -*- coding: utf-8 -*-
"""注册 / 登录 / 当前用户。"""
from __future__ import annotations

from fastapi import APIRouter

from app.constants import Code, Role
from app.deps import CurrentUser, DbSession
from app.errors import BizError, ok
from app.models import SysUser
from app.schemas import LoginIn, RegisterIn, UserOut
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/register")
def register(body: RegisterIn, db: DbSession) -> dict:
    """注册：密码 bcrypt 哈希入库；用户名唯一；禁止注册管理员。"""
    role = body.role.upper()
    allowed = {r.value for r in Role}
    # 管理员只能由演示数据 / 数据库侧预置，不允许通过注册接口创建
    if role == Role.ADMIN.value:
        raise BizError(Code.NO_PERMISSION, "不允许注册管理员角色", 403)
    if role not in allowed:
        raise BizError(Code.INVALID_PARAM, "非法角色", 422)
    if db.query(SysUser).filter(SysUser.username == body.username).first() is not None:
        raise BizError(Code.UNIQUE_CONFLICT, "用户名已存在", 409)

    # T3：schema / hash_password 已按字节挡下超长口令，这里再兜底防任何绕过路径
    try:
        hashed = hash_password(body.password)
    except ValueError:
        raise BizError(Code.INVALID_PARAM, "口令不合法（超过 72 字节），请缩短后重试", 422) from None

    user = SysUser(
        username=body.username,
        password_hash=hashed,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return ok(UserOut.model_validate(user).model_dump(mode="json"))


@router.post("/login")
def login(body: LoginIn, db: DbSession) -> dict:
    """登录：校验口令后用 PyJWT 签发 Bearer token。"""
    user = db.query(SysUser).filter(SysUser.username == body.username).first()
    # 用户名或口令错误统一提示，避免枚举账号
    if user is None or not verify_password(body.password, user.password_hash):
        raise BizError(Code.NOT_LOGIN, "用户名或密码错误", 401)
    token = create_access_token(str(user.id))
    return ok(
        {
            "access_token": token,
            "token_type": "bearer",
            "user": UserOut.model_validate(user).model_dump(mode="json"),
        }
    )


@router.get("/me")
def me(current_user: CurrentUser) -> dict:
    """当前登录用户（受保护接口，未登录返回 401）。"""
    return ok(UserOut.model_validate(current_user).model_dump(mode="json"))
