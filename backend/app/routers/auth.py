# -*- coding: utf-8 -*-
"""注册 / 登录 / 当前用户。"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError

from app.constants import Code, Role
from app.deps import CurrentUser, DbSession
from app.errors import BizError, ok
from app.models import SysUser
from app.schemas import (
    AdminUserCreate,
    AdminUserUpdate,
    LoginIn,
    RegisterIn,
    UserOut,
    page_payload,
)
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["认证"])


def _next_user_id(db) -> int:
    """账号 ID 连续递增：取当前最大 ID + 1。

    ID 是账号的唯一且不可变标识（列表只读展示、接口不提供修改入口），新增只往后追加。
    之所以显式分配而不依赖 AUTO_INCREMENT：历史测试账号反复增删会把自增序列顶到很高
    的空洞值，界面就会出现 1、2、111 这类断层；显式取 max+1 保证「从小到大、连续」。
    """
    current = db.query(func.max(SysUser.id)).scalar()
    return int(current or 0) + 1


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
        id=_next_user_id(db),
        username=body.username,
        password_hash=hashed,
        role=role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError(Code.UNIQUE_CONFLICT, "账号创建冲突，请重试", 409) from None
    db.refresh(user)
    return ok(UserOut.model_validate(user).model_dump(mode="json"))


@router.post("/login")
def login(body: LoginIn, db: DbSession) -> dict:
    """登录：校验口令后用 PyJWT 签发 Bearer token。"""
    user = db.query(SysUser).filter(SysUser.username == body.username).first()
    # 用户名或口令错误统一提示，避免枚举账号
    if user is None or not verify_password(body.password, user.password_hash):
        raise BizError(Code.NOT_LOGIN, "用户名或密码错误", 401)
    # sub 用用户名而非自增 ID：ID 可因角色顺序重排而变化，用户名稳定，避免旧 token 错位到别的角色
    token = create_access_token(user.username)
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


# ---------- 管理员用户管理（仅 ADMIN） ----------
# 注意：sys_user 属已锁定的 6 张表之一，此处只做行级读写，绝不增删列（无 ALTER/新增表）。
# 暂不实现「启用 / 禁用」状态位——那需要新增列，违背「运行期只做读写、绝不改动表结构」。
# 管理动作覆盖：列表、新建（可指定角色，含 ADMIN）、改角色 / 重置口令、删除（自锁 + 演示账号保护）。


def require_admin(current_user: CurrentUser) -> SysUser:
    """用户管理门禁：仅管理员可访问；与 require_engineer 同构，互不越权。"""
    if current_user.role != Role.ADMIN.value:
        raise BizError(Code.NO_PERMISSION, "仅管理员可访问用户管理", 403)
    return current_user


AdminUser = Annotated[SysUser, Depends(require_admin)]


@router.get("/users")
def list_users(
    admin: AdminUser,
    db: DbSession,
    role: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """管理员列出全部账号（可按角色 / 关键字筛选）；演示账号也被列出以便识别。"""
    query = db.query(SysUser)
    if role:
        query = query.filter(SysUser.role == role.upper())
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(SysUser.username.ilike(like))
    total = query.count()
    # 展示顺序：先按角色（类型）分组，组内按 ID 从小到大。
    # ID 是固定且不可变的标识，不参与分组重排——新增 ADMIN 会归到 ADMIN 组，但 ID 仍是新号。
    role_order = case(
        (SysUser.role == Role.ADMIN.value, 0),
        (SysUser.role == Role.ENGINEER.value, 1),
        (SysUser.role == Role.QUALITY.value, 2),
        (SysUser.role == Role.PURCHASE.value, 3),
        (SysUser.role == Role.WORKSHOP.value, 4),
        else_=9,
    )
    rows = (
        query.order_by(role_order, SysUser.id)
        .offset((max(page, 1) - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [UserOut.model_validate(u).model_dump(mode="json") for u in rows]
    return ok(page_payload(items, total, page, page_size))


@router.post("/users")
def create_user(body: AdminUserCreate, admin: AdminUser, db: DbSession) -> dict:
    """管理员新建账号：可指定任意角色（含 ADMIN）；用户名唯一。"""
    role = body.role.upper()
    if role not in {r.value for r in Role}:
        raise BizError(Code.INVALID_PARAM, "非法角色", 422)
    if db.query(SysUser).filter(SysUser.username == body.username).first() is not None:
        raise BizError(Code.UNIQUE_CONFLICT, "用户名已存在", 409)
    try:
        hashed = hash_password(body.password)
    except ValueError:
        raise BizError(Code.INVALID_PARAM, "口令不合法（超过 72 字节），请缩短后重试", 422) from None
    user = SysUser(id=_next_user_id(db), username=body.username, password_hash=hashed, role=role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError(Code.UNIQUE_CONFLICT, "账号创建冲突，请重试", 409) from None
    db.refresh(user)
    return ok(UserOut.model_validate(user).model_dump(mode="json"))


@router.put("/users/{user_id}")
def update_user(
    user_id: int, body: AdminUserUpdate, admin: AdminUser, db: DbSession
) -> dict:
    """管理员改账号：改角色或重置口令（口令留空则不修改）。"""
    user = db.get(SysUser, user_id)
    if user is None:
        raise BizError(Code.NOT_FOUND, "用户不存在", 404)
    if body.role is not None:
        role = body.role.upper()
        if role not in {r.value for r in Role}:
            raise BizError(Code.INVALID_PARAM, "非法角色", 422)
        # 不允许把唯一的最后一个管理员改成非管理员，避免锁死系统。
        if user.role == Role.ADMIN.value and role != Role.ADMIN.value:
            if db.query(SysUser).filter(SysUser.role == Role.ADMIN.value).count() <= 1:
                raise BizError(Code.NO_PERMISSION, "至少保留一个管理员", 403)
        user.role = role
    if body.password:
        try:
            user.password_hash = hash_password(body.password)
        except ValueError:
            raise BizError(Code.INVALID_PARAM, "口令不合法（超过 72 字节），请缩短后重试", 422) from None
    db.commit()
    db.refresh(user)
    return ok(UserOut.model_validate(user).model_dump(mode="json"))


@router.delete("/users/{user_id}")
def delete_user(user_id: int, admin: AdminUser, db: DbSession) -> dict:
    """管理员删除账号：禁止删除自己，禁止删除演示账号（保护 90 秒演示），最后一个管理员不可删。"""
    user = db.get(SysUser, user_id)
    if user is None:
        raise BizError(Code.NOT_FOUND, "用户不存在", 404)
    if user.id == admin.id:
        raise BizError(Code.NO_PERMISSION, "不能删除当前登录的管理员账号", 403)
    # 演示账号受保护：删除会破坏 90 秒演示的预置角色闭环，故只允许删除非演示账号。
    if user.username in {"engineer1", "quality1", "purchase1", "workshop1", "admin1"}:
        raise BizError(Code.NO_PERMISSION, "演示账号不可删除（保护 90 秒演示路径）", 403)
    if user.role == Role.ADMIN.value and db.query(SysUser).filter(
        SysUser.role == Role.ADMIN.value
    ).count() <= 1:
        raise BizError(Code.NO_PERMISSION, "至少保留一个管理员", 403)
    db.delete(user)
    db.commit()
    return ok({"id": user_id})
