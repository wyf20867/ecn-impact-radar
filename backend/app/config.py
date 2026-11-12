# -*- coding: utf-8 -*-
"""应用配置：从 .env / 环境变量读取，统一用 pydantic-settings 管理。

本地开发默认值仅供复现环境使用；真实部署必须通过环境变量覆盖，不把真实密钥写死在代码里。
"""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """运行期配置。字段名与 .env 键名大小写不敏感对应。"""

    # 数据库连接串：指向本地 MySQL 8 的本项目独立库 ecn_radar_b1
    # 注意：同名库 ecn_radar 已被另一个 ECN 项目占用（含真实数据），本项目不得复用
    db_url: str = "mysql+pymysql://root:root@127.0.0.1:3306/ecn_radar_b1?charset=utf8mb4"
    # JWT 签名密钥：本地开发占位值，部署必须覆盖
    jwt_secret: str = "local-dev-only-please-change-me"
    # token 有效期（分钟），默认 24 小时
    jwt_expire_minutes: int = 60 * 24
    # 业务时区，供时间字段说明与展示使用
    tz: str = "Asia/Shanghai"

    model_config = SettingsConfigDict(
        # 固定到 backend/.env，避免受启动目录影响
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
