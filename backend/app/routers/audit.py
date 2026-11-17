# -*- coding: utf-8 -*-
"""操作留痕查询（只读）：从现有 4 张业务表汇总历史操作，不新增业务表。

数据来源与语义：
- ecn：建单（created_by / created_at）
- impact_item：影响项生成或更新（updated_by / updated_at）
- signoff：会签确认 / 退回（approver / signed_at，append-only 每次动作一行）
- change_log：台账动作（operator / created_at，含提交会签 / 换版 / 发布等）
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.errors import ok
from app.models import ChangeLog, Ecn, ImpactItem, Signoff

router = APIRouter(prefix="/audit", tags=["操作留痕"])


def _fmt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


@router.get("/history")
def audit_history(
    db: DbSession,
    current_user: CurrentUser,
    limit: int = Query(200, ge=1, le=1000),
) -> dict:
    """汇总库中已有的历史操作，按时间倒序返回；只读，不写任何表。"""
    entries: list[dict[str, object]] = []

    for e in db.execute(select(Ecn)).scalars().all():
        entries.append({
            "at": _fmt(e.created_at), "module": "ECN 录入", "action": "新增",
            "target": e.ecn_no, "detail": f"零件号 {e.part_no}/{e.part_version}；{e.title or ''}",
            "operator": e.created_by or "",
        })

    for it in db.execute(select(ImpactItem)).scalars().all():
        ecn = db.get(Ecn, it.ecn_id)
        entries.append({
            "at": _fmt(it.updated_at or it.created_at), "module": "影响项",
            "action": "更新" if it.updated_at and it.updated_at != it.created_at else "生成",
            "target": ecn.ecn_no if ecn else f"ECN#{it.ecn_id}",
            "detail": f"{it.object_type}：{it.object_ref}（{it.source or 'manual'}）",
            "operator": it.updated_by or "",
        })

    for s in db.execute(select(Signoff)).scalars().all():
        ecn = db.get(Ecn, s.ecn_id)
        action = "确认" if s.status == "approved" else "退回" if s.status == "rejected" else "待签"
        entries.append({
            "at": _fmt(s.signed_at or s.created_at), "module": "会签", "action": action,
            "target": ecn.ecn_no if ecn else f"ECN#{s.ecn_id}",
            "detail": f"{s.role} {s.opinion or ''}".strip(),
            "operator": s.approver or "",
        })

    for c in db.execute(select(ChangeLog)).scalars().all():
        ecn = db.get(Ecn, c.ecn_id)
        detail = c.action or ""
        if c.from_version or c.to_version:
            detail += f" {c.from_version or ''}→{c.to_version or ''}"
        entries.append({
            "at": _fmt(c.created_at), "module": "台账", "action": c.action or "登记",
            "target": ecn.ecn_no if ecn else f"ECN#{c.ecn_id}",
            "detail": detail.strip(),
            "operator": c.operator or "",
        })

    entries.sort(key=lambda x: str(x["at"]), reverse=True)
    # 直接调用（非 HTTP）时 limit 可能是 Query 对象，兜底为 200
    size = limit if isinstance(limit, int) else 200
    return ok({"items": entries[:size], "total": len(entries)})
