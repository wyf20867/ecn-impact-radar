# -*- coding: utf-8 -*-
"""智能体预核对（只读）：经编排器跑 A1–A3 召回，展示"提交会签前"的智能体建议。

红线：本接口只读，不写任何业务表、不进 A4/A5、不提交会签、不发布；
仅工艺员（写角色）可调用，因为它是录入流程的一部分。真正的落库与确认仍走
影响项 CRUD 与提交会签流程。

项目三增量：``mode`` 指定确定性意图路由（auto/routine/miss_scan/version_change），
新增 SSE 端点 ``GET /agent/preview-stream`` 逐段推送 runlog；两者都只复用
``run_preview`` 的结果，不额外调模型、不写库。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import AsyncIterator

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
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
    """预核对输入：一段 ECN 变更文本 + 可选的确定性路由模式。"""

    text: str = Field(min_length=4, max_length=2000, description="变更描述，至少 4 字")
    # 兼容既有调用：默认 auto 走关键词自动路由；非法值在编排器内降级 auto。
    mode: str = Field(
        default="auto",
        description="意图模式：auto/routine/miss_scan/version_change（默认 auto，纯规则分流）",
    )


@router.post("/preview")
async def preview(body: PreviewIn, current_user: EngineerUser) -> dict:
    """只读预核对：返回路由决策、执行计划、A1 要点、召回候选与完整 Trace，零写入。"""
    result = await run_preview(body.text, use_llm=False, mode=body.mode)
    if not result.get("ok"):
        # 召回阶段失败（如缺零件号转人工）如实返回，不伪造候选
        return ok(result)
    return ok(result)


@router.get("/preview-stream")
async def preview_stream(
    current_user: EngineerUser,
    text: str = Query(..., min_length=4, max_length=2000, description="变更描述，至少 4 字"),
    mode: str = Query("auto", description="auto/routine/miss_scan/version_change"),
) -> StreamingResponse:
    """SSE 流式预览：复用一次 run_preview 结果，把 runlog 逐条推送，末尾 ``[DONE]``。

    流式端点只是"已有结果的分段展示"：不额外调用模型、不写库、不改变预览红线；
    前端可据此演示"先规划（route/plan 见 /agent/preview）再逐段执行"的过程。
    """
    result = await run_preview(text, use_llm=False, mode=mode)

    async def _events() -> AsyncIterator[str]:
        """按 SSE 规范逐条发送 ``data: {json}\\n\\n``，最后发送结束哨兵。"""
        for record in result.get("runlog", []):
            yield "data: " + json.dumps(record, ensure_ascii=False) + "\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
