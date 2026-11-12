# -*- coding: utf-8 -*-
"""密码哈希与 JWT 令牌工具。

密码用 bcrypt 加盐哈希后入库，绝不存明文；登录成功后用 PyJWT 签发 Bearer token。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import settings

_ALGORITHM = "HS256"


def hash_password(raw: str) -> str:
    """把明文口令转成 bcrypt 哈希字符串。"""
    # bcrypt 5.x 对 >72 字节口令抛 ValueError；按字节校验，避免冒泡成 500
    if len(raw.encode("utf-8")) > 72:
        raise ValueError("password exceeds bcrypt 72-byte limit")
    return bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(raw: str, hashed: str) -> bool:
    """校验明文口令与库中哈希是否匹配。"""
    try:
        return bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(subject: str) -> str:
    """按用户标识签发带过期时间的 JWT。"""
    now = datetime.now(timezone.utc)
    payload: dict[str, object] = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=_ALGORITHM)


def decode_access_token(token: str) -> dict[str, object] | None:
    """解析并校验 JWT；无效 / 过期一律返回 None，由上层转成未登录错误。"""
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[_ALGORITHM])
    except jwt.PyJWTError:
        return None
