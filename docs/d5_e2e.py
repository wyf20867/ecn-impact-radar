# -*- coding: utf-8 -*-
"""D5 90 秒演示路径 · HTTP 端到端实测脚本（本地复现用模拟数据）。

前提：
    1) MySQL 业务库 ecn_radar 已建 6 张表，并运行过 `uv run python backend/seed.py`；
    2) 运行过 `uv run python mcp_server/ingest.py`（doc_index + Chroma 语料入库）；
    3) 后端已启动：`uv run uvicorn app.main:app --app-dir backend --port 8000`。

运行：
    uv run python docs/d5_e2e.py
    ECN_BASE_URL=http://127.0.0.1:8000 uv run python docs/d5_e2e.py

脚本按 docs/项目文档/10-D5-90秒演示路径.md 的页面顺序发真实 HTTP 请求，覆盖：
    登录 → 录入 ECN → RAG 依据回链 → 影响项增删改 → 提交前必列校验 → 人工确认提交
    → 四方会签（管理员代签被拒）→ 台账换版 → 默认不发布 → 人工发布 → 安全件变体。

所有造出来的记录都保留在库里，统一带「本地复现用模拟数据」字样，不删表 / 不清表。
"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any

import httpx

BASE_URL = os.getenv("ECN_BASE_URL", "http://127.0.0.1:8000")
# 与 backend/seed.py 的 DEMO_PASSWORD 保持一致（本地复现用，非真实凭据）
PASSWORD = os.getenv("ECN_DEMO_PASSWORD", "demo123456")
TIMEOUT = 40.0  # /docs/search 会拉起 MCP server 子进程，普通 10s 不够

_pass = 0
_fail = 0
_steps: list[dict[str, Any]] = []
_started = time.perf_counter()


def check(name: str, cond: bool, resp: httpx.Response | None = None) -> None:
    """打印单条断言并累计，同时记入步骤耗时表。"""
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"[PASS] {name}")
    else:
        _fail += 1
        detail = ""
        if resp is not None:
            detail = f" :: HTTP {resp.status_code} {resp.text[:200]}"
        print(f"[FAIL] {name}{detail}")


def body(resp: httpx.Response) -> dict[str, Any]:
    try:
        value = resp.json()
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def data(resp: httpx.Response) -> dict[str, Any]:
    value = body(resp).get("data")
    return value if isinstance(value, dict) else {}


def items(resp: httpx.Response) -> list[dict[str, Any]]:
    value = data(resp).get("items")
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def code(resp: httpx.Response) -> int:
    return int(body(resp).get("code", -999))


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def step(page: str, action: str, note: str = "") -> None:
    _steps.append(
        {
            "t_sec": round(time.perf_counter() - _started, 2),
            "page": page,
            "action": action,
            "note": note,
        }
    )
    print(f"--- [{_steps[-1]['t_sec']:>6.2f}s] {page}：{action}")


def login(client: httpx.Client, username: str) -> str:
    r = client.post(
        "/auth/login", json={"username": username, "password": PASSWORD}
    )
    if code(r) != 0:
        raise RuntimeError(
            f"演示账号 {username} 登录失败：HTTP {r.status_code} {r.text[:160]}；"
            "请先运行 uv run python backend/seed.py"
        )
    return str(data(r).get("access_token", ""))


def new_ecn(client: httpx.Client, h: dict[str, str], tag: str, safety: int = 0) -> int:
    r = client.post(
        "/ecn",
        headers=h,
        json={
            "ecn_no": f"ECN-D5-{tag}-{uuid.uuid4().hex[:8]}",
            "title": f"本地复现用模拟数据-D5 演示-{tag}",
            "part_no": "DEMO-PART-001",
            "part_version": "A",
            "summary": "本地复现用模拟数据：D5 90 秒演示路径主样本。",
            "safety_flag": safety,
        },
    )
    return int(data(r).get("id", 0))


def add_item(
    client: httpx.Client,
    h: dict[str, str],
    ecn_id: int,
    obj_type: str,
    ref: str,
    file_name: str,
    page: str,
) -> int:
    r = client.post(
        "/impact-items",
        headers=h,
        json={
            "ecn_id": ecn_id,
            "object_type": obj_type,
            "object_ref": ref,
            "evidence_file": file_name,
            "evidence_page": page,
            "source": "d5_demo",
        },
    )
    return int(data(r).get("id", 0))


def main() -> int:
    client = httpx.Client(base_url=BASE_URL, timeout=TIMEOUT)
    try:
        # ---------- 页面 1：登录 / 注册 ----------
        step("1 登录注册", "工艺员登录")
        eng = login(client, "engineer1")
        h = auth(eng)
        check("工艺员登录拿到 token", len(eng) > 20)
        r = client.get("/health")
        check("后端 health 已切到 D5", data(r).get("stage") == "D5", r)

        # ---------- 页面 2：ECN 录入 ----------
        step("2 ECN 录入", "新建一份普通件 ECN（draft）")
        ecn_id = new_ecn(client, h, "MAIN")
        check("新建 ECN 成功且 id>0", ecn_id > 0)
        r = client.get(f"/ecn/{ecn_id}", headers=h)
        check("新单初始状态 draft", data(r).get("status") == "draft", r)

        # ---------- 页面 3：影响项核对 · 依据回链 ----------
        step("3 影响项核对", "MCP RAG 检索 + 点开原文预览")
        r = client.get(
            "/docs/search",
            headers=h,
            params={"q": "作业指导书 密封圈 装配扭矩", "part_no": "DEMO-PART-001", "top_k": 3},
        )
        d = data(r)
        hits = items(r)
        check(
            "/docs/search 是真实 MCP RAG（enabled/source 正确）",
            code(r) == 0 and d.get("enabled") is True and d.get("source") == "mcp:doc_search",
            r,
        )
        check("检索有命中且每条带 file_name + page", len(hits) > 0 and all(
            str(x.get("file_name", "")).strip() and str(x.get("page", "")).strip()
            for x in hits
        ), r)
        hit = hits[0] if hits else {}
        r = client.get(
            "/docs/preview",
            headers=h,
            params={"file_name": hit.get("file_name", ""), "page": hit.get("page", "")},
        )
        pv = data(r)
        check(
            "依据可点开：preview 返回原文且标注模拟数据",
            code(r) == 0 and bool(str(pv.get("text", "")).strip()) and pv.get("simulated") is True,
            r,
        )
        check(
            "回链闭环：preview 的 chunk_id 与检索命中一致",
            bool(hit) and str(pv.get("chunk_id", "")) == str(hit.get("chunk_id", "")),
            r,
        )
        r = client.get(
            "/docs/preview", headers=h,
            params={"file_name": "WI_DEMO_001.pdf", "page": "12"},
        )
        check("D2 占位文件名无法回链 -> 404（不伪造依据）", r.status_code == 404, r)

        # ---------- 页面 3：增删改 + 人工确认点 ----------
        step("3 影响项核对", "列 BOM 节点 / 作业指导书 / 检具清单，并人工增删改")
        bom_id = add_item(client, h, ecn_id, "BOM_NODE", "DEMO-PART-001/A",
                          str(hit.get("file_name", "")), str(hit.get("page", "")))
        wi_id = add_item(client, h, ecn_id, "WORK_INSTRUCTION", "WI-DEMO-001",
                         str(hit.get("file_name", "")), str(hit.get("page", "")))
        gauge_id = add_item(client, h, ecn_id, "GAUGE_LIST", "GL-DEMO-001",
                            "GL-DEMO-PART-001-A.pdf", "P1")
        check("三条影响项（含两类必列）写入成功", all(x > 0 for x in (bom_id, wi_id, gauge_id)))
        # 改：把检具清单依据换到另一真实登记页（人工核对后回填）
        r = client.put(
            f"/impact-items/{gauge_id}", headers=h,
            json={"evidence_file": "GL-DEMO-PART-001-A.pdf", "evidence_page": "P2"},
        )
        check("人工修改依据出处成功", code(r) == 0, r)
        # 删：误列可接受，人工可删掉一条；再由必列校验演示「漏列不可接受」
        r = client.delete(f"/impact-items/{wi_id}", headers=h)
        check("人工删除误列项成功", code(r) == 0, r)
        r = client.post(f"/ecn/{ecn_id}/submit", headers=h)
        check("缺 WORK_INSTRUCTION 时提交会签被拒（必列校验）",
              r.status_code in (400, 409, 422) and code(r) != 0, r)
        r = client.get(f"/ecn/{ecn_id}", headers=h)
        check("被拒后主单仍停 draft（未越级推进）", data(r).get("status") == "draft", r)
        # 补回必列项，模拟 A3 检索后 A4 合并
        wi_id = add_item(client, h, ecn_id, "WORK_INSTRUCTION", "WI-DEMO-001",
                         str(hit.get("file_name", "")), str(hit.get("page", "")))
        r = client.delete(f"/impact-items/{gauge_id}", headers=h)
        check("误列项由人工删掉（漏列不可接受、误列可接受）", code(r) == 0, r)
        r = client.get("/impact-items", headers=h, params={"ecn_id": ecn_id})
        ready = items(r)
        check("提交前清单每条都有文件 + 页码", len(ready) == 2 and all(
            str(x.get("evidence_file", "")).strip() and str(x.get("evidence_page", "")).strip()
            for x in ready
        ), r)

        step("3 影响项核对", "人工二次确认后提交会签")
        r = client.post(f"/ecn/{ecn_id}/submit", headers=h)
        check("提交成功 draft -> pending", code(r) == 0 and data(r).get("status") == "pending", r)
        r = client.get("/change-logs", headers=h, params={"ecn_id": ecn_id})
        check("台账记下「提交会签」基线事件（第 11 问 A 取数点）",
              any(x.get("action") == "提交会签" for x in items(r)), r)

        # ---------- 页面 4：会签（四方 + 管理员代签被拒） ----------
        step("4 会签", "四方依次确认；管理员代签被拒")
        admin = login(client, "admin1")
        r = client.post(
            "/signoffs", headers=auth(admin),
            json={"ecn_id": ecn_id, "role": "ENGINEER", "action": "approve", "opinion": "代签尝试"},
        )
        check("管理员代签被拒 -> 403 / 1002", r.status_code == 403 and code(r) == 1002, r)
        roles = ("engineer1", "quality1", "purchase1", "workshop1")
        role_names = ("ENGINEER", "QUALITY", "PURCHASE", "WORKSHOP")
        for idx, (user, role) in enumerate(zip(roles, role_names)):
            token = eng if user == "engineer1" else login(client, user)
            r = client.post(
                "/signoffs", headers=auth(token),
                json={"ecn_id": ecn_id, "role": role, "action": "approve",
                      "opinion": f"本地复现用模拟数据-{role}-D5 演示确认"},
            )
            expected = "signed" if idx == len(roles) - 1 else "pending"
            check(
                f"{role} 确认后主单 = {expected}",
                code(r) == 0 and data(r).get("ecn_status") == expected,
                r,
            )
        r = client.get("/signoffs", headers=h, params={"ecn_id": ecn_id})
        check("会签留痕 append-only：4 条 approved 全在", sum(
            1 for x in items(r) if x.get("status") == "approved"
        ) == 4, r)

        # ---------- 页面 5：变更台账 / 换版 / 人工发布 ----------
        step("5 变更台账", "登记换版 A -> B 并通知车间")
        r = client.post(
            "/change-logs", headers=h,
            json={"ecn_id": ecn_id, "action": "换版登记（D5 演示）",
                  "from_version": "A", "to_version": "B", "workshop_notified": 1},
        )
        check("登记台账成功 signed -> logged", code(r) == 0, r)
        r = client.get(f"/ecn/{ecn_id}", headers=h)
        check("登记后停在 logged，未被自动发布", data(r).get("status") == "logged", r)
        r = client.get("/change-logs", headers=h, params={"ecn_id": ecn_id})
        logs = items(r)
        check("换版展示可取到 A -> B 与「已通知换版」", any(
            x.get("from_version") == "A" and x.get("to_version") == "B"
            and x.get("workshop_notified") == 1 for x in logs
        ), r)
        check("发布前 published_at 为空（发布权在人）", all(
            not x.get("published_at") for x in logs
        ), r)

        step("5 变更台账", "人点击「人工发布」")
        r = client.post(f"/ecn/{ecn_id}/publish", headers=h)
        check("人工发布成功 logged -> published", code(r) == 0 and data(r).get("status") == "published", r)
        r = client.get("/change-logs", headers=h, params={"ecn_id": ecn_id})
        check("发布时刻回写台账", any(x.get("published_at") for x in items(r)), r)

        # ---------- 红线变体：安全件四方齐签可走通 ----------
        step("4/5 会签与台账", "安全件变体：四方齐签 + 质量本人签")
        safe_id = new_ecn(client, h, "SAFE", safety=1)
        add_item(client, h, safe_id, "BOM_NODE", "SAFE-BOM",
                 str(hit.get("file_name", "")), str(hit.get("page", "")))
        add_item(client, h, safe_id, "WORK_INSTRUCTION", "SAFE-WI",
                 str(hit.get("file_name", "")), str(hit.get("page", "")))
        r = client.post(f"/ecn/{safe_id}/submit", headers=h)
        check("安全件提交会签成功", code(r) == 0, r)
        for user, role in zip(roles, role_names):
            token = eng if user == "engineer1" else login(client, user)
            r = client.post(
                "/signoffs", headers=auth(token),
                json={"ecn_id": safe_id, "role": role, "action": "approve", "opinion": "安全件确认"},
            )
            check(f"安全件 {role} 会签未被排他拦截", code(r) == 0, r)
        r = client.post(
            "/change-logs", headers=h,
            json={"ecn_id": safe_id, "action": "安全件换版登记", "from_version": "A",
                  "to_version": "B", "workshop_notified": 1},
        )
        check("安全件有质量本人签可进 logged（必要条件非排他）", code(r) == 0, r)
        r = client.get(f"/ecn/{safe_id}", headers=h)
        check("安全件默认停 logged，不自动发布", data(r).get("status") == "logged", r)
    finally:
        client.close()

    print("-" * 72)
    print(f"D5 90 秒演示路径实测：PASS {_pass} / FAIL {_fail}；"
          f"总耗时 {time.perf_counter() - _started:.1f}s（含 MCP 子进程启动）")
    print(json.dumps(_steps, ensure_ascii=False, indent=2))
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
