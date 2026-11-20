# -*- coding: utf-8 -*-
"""智能体预核对（只读）：经编排器跑 A1–A3 召回，展示"提交会签前"的智能体建议。

红线：本接口只读，不写任何业务表、不进 A4/A5、不提交会签、不发布；
仅工艺员（写角色）可调用，因为它是录入流程的一部分。真正的落库与确认仍走
影响项 CRUD 与提交会签流程。
"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.deps import EngineerUser
from app.errors import ok

# agent.py 位于 backend/app/routers/，parents[3] 即项目根；
# uvicorn --app-dir backend 启动时项目根未必在 sys.path，需要显式加入才能 import agent。
# orchestrator 及其 a1..a5 用脚本式导入（from base import ...），故 agent/ 目录也要入 sys.path。
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
for _p in (str(_PROJECT_ROOT), str(_PROJECT_ROOT / "agent")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from agent.orchestrator import run_preview  # noqa: E402

router = APIRouter(prefix="/agent", tags=["智能体"])


class PreviewIn(BaseModel):
    """预核对输入：一段 ECN 变更文本。"""

    text: str = Field(min_length=4, max_length=2000, description="变更描述，至少 4 字")


@router.post("/preview")
async def preview(body: PreviewIn, current_user: EngineerUser) -> dict:
    """只读预核对：返回 A1 要点 + BOM/文档召回候选（带依据），零写入。"""
    result = await run_preview(body.text, use_llm=False)
    if not result.get("ok"):
        # 召回阶段失败（如缺零件号转人工）如实返回，不伪造候选
        return ok(result)
    return ok(result)
