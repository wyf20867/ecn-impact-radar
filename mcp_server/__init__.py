# -*- coding: utf-8 -*-
"""ECN 影响雷达｜D3 独立 MCP server 包。

只放 MCP 工具、离线向量、入库脚本与自检；不改动业务库表结构，
不启动常驻服务（stdio 由 MCP client 按需拉起），运行期向量产物落 data/chroma/。
"""
