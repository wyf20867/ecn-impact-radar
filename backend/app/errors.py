# -*- coding: utf-8 -*-
"""统一返回结构、业务异常与全局异常处理器。

所有接口成功一律 {"code":0,"msg":"ok","data":...}；
业务失败抛 BizError，由其转成非 0 code + 合理的 HTTP 状态码；
Pydantic V2 校验失败与 Starlette HTTPException 也统一转成同一格式。
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.constants import Code
from app.schemas import Resp

logger = logging.getLogger("ecn")


class BizError(Exception):
    """业务异常：携带业务错误码、提示与 HTTP 状态码。"""

    def __init__(self, code: int, msg: str, http_status: int = 400) -> None:
        self.code = code
        self.msg = msg
        self.http_status = http_status
        super().__init__(msg)


def ok(data: Any = None) -> dict[str, Any]:
    """构造统一成功返回（外壳由 Pydantic V2 的 Resp 定义）。"""
    return Resp(data=data).model_dump()


def _resp(code: int, msg: str, data: Any, http_status: int) -> JSONResponse:
    return JSONResponse(
        status_code=http_status,
        content={"code": code, "msg": msg, "data": data},
    )


def _clean_validation_errors(exc: RequestValidationError) -> list[dict[str, Any]]:
    """只提取可 JSON 序列化的字段，避开 Pydantic errors() 中不可序列化的 ctx 对象。"""
    cleaned: list[dict[str, Any]] = []
    for err in exc.errors():
        cleaned.append(
            {
                "loc": [str(x) for x in err.get("loc", [])],
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
        )
    return cleaned


def _validation_message(exc: RequestValidationError) -> str:
    """把常见字段的校验失败翻成可操作的提示，避免一律弹「参数非法」。"""
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", [])]
        if "password" in loc:
            return "密码不合规：需 6~72 字符，且 UTF-8 编码不超过 72 字节"
        if "username" in loc:
            return "用户名不合规：需 1~64 字符，不能为空"
        if "role" in loc:
            return "角色不合规：请选择有效的角色"
    return "参数非法"


def register_exception_handlers(app: FastAPI) -> None:
    """把各类异常统一收敛成 {code,msg,data} 格式。"""

    @app.exception_handler(BizError)
    async def _biz(request: Request, exc: BizError) -> JSONResponse:
        return _resp(exc.code, exc.msg, None, exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic V2 校验失败：统一成 1003 + 422；msg 指向具体字段，data 带字段级明细
        return _resp(
            Code.INVALID_PARAM,
            _validation_message(exc),
            _clean_validation_errors(exc),
            422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # 401 / 403 / 404 等映射到对应业务码，保证错误码表一致
        mapping = {
            401: Code.NOT_LOGIN,
            403: Code.NO_PERMISSION,
            404: Code.NOT_FOUND,       # 1004：资源 / 路由不存在
            405: Code.NOT_FOUND,       # 1004：方法不被允许，等同操作不存在，不再误用 1003 参数非法
        }
        if exc.status_code in mapping:
            code = mapping[exc.status_code]
        elif exc.status_code >= 500:
            code = Code.INTERNAL       # 1500：服务端错误，不再复用 1003
        else:
            code = Code.NOT_FOUND
        msg = str(exc.detail) if exc.detail else "请求错误"
        return _resp(code, msg, None, exc.status_code)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        # 兜底：不向调用方外泄内部堆栈，仅本地日志记录
        logger.exception("未预期异常", exc_info=exc)
        # 兜底 500 用专用码 1500，不再复用参数非法的 1003
        return _resp(Code.INTERNAL, "服务内部错误", None, 500)
