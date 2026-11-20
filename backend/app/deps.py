# -*- coding: utf-8 -*-
"""鉴权依赖：解析 Bearer token，取当前登录用户。"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.constants import Code
from app.database import get_db
from app.errors import BizError
from app.models import SysUser
from app.rules import assert_write_role
from app.security import decode_access_token

# auto_error=False：无 token 时由我们主动抛 1001 未登录（401），便于统一错误码。
_bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbSession,
) -> SysUser:
    """从 Authorization: Bearer <token> 还原当前用户；失败一律 401 + code 1001。"""
    token = credentials.credentials if credentials else None
    if not token:
        raise BizError(Code.NOT_LOGIN, "未登录或缺少 Bearer token", 401)
    payload = decode_access_token(str(token))
    if payload is None:
        raise BizError(Code.NOT_LOGIN, "登录已失效，请重新登录", 401)
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise BizError(Code.NOT_LOGIN, "登录信息无效", 401)
    # 旧 token 的 sub 是纯数字 ID，ID 重排后会错位到别的角色，一律判失效要求重新登录
    if sub.isdigit():
        raise BizError(Code.NOT_LOGIN, "登录信息已变更，请重新登录", 401)
    user = db.query(SysUser).filter(SysUser.username == sub).first()
    if user is None:
        raise BizError(Code.NOT_LOGIN, "用户不存在，请重新登录", 401)
    return user


CurrentUser = Annotated[SysUser, Depends(get_current_user)]


def require_engineer(current_user: CurrentUser) -> SysUser:
    """写操作角色门禁：仅工艺员可写，其余角色只读 + 会签，管理员也不获得写权。

    用在 ECN 增删改、影响项增删改、submit / publish、POST /change-logs 等写动作上；
    会签动作（POST /signoffs）不经过此依赖，由各角色签自己那一栏。
    角色判定统一调用 rules.assert_write_role，与智能体写路径共用同一份口径。
    """
    assert_write_role(current_user.role)
    return current_user


EngineerUser = Annotated[SysUser, Depends(require_engineer)]
