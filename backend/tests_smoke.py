# -*- coding: utf-8 -*-
"""HTTP 冒烟脚本：对已启动的真实服务发请求。

运行：
    uv run python backend/tests_smoke.py
    ECN_BASE_URL=http://127.0.0.1:8000 uv run python backend/tests_smoke.py

前提：服务已启动（见 backend/README.md）。脚本自包含，不依赖 seed 数据；
若已运行 seed.py，会额外验证管理员代签被拒。

覆盖：health / 注册 / 登录 / 当前用户 / ECN CRUD / 影响项 CRUD / 会签 / 台账 /
      401 / 403 / 非法输入 / 唯一冲突 / 依据出处 / 必列类型 / 状态机 /
      安全件质量签 / 驳回回流。
"""
from __future__ import annotations

import os
import sys
import uuid

import httpx

BASE_URL = os.getenv("ECN_BASE_URL", "http://127.0.0.1:8000")
TIMEOUT = 10.0

_pass = 0
_fail = 0


def check(name: str, cond: bool, resp: httpx.Response | None = None) -> None:
    """打印单条断言结果并累计计数。"""
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"[PASS] {name}")
    else:
        _fail += 1
        detail = ""
        if resp is not None:
            detail = f"{resp.status_code} {resp.text[:160]}"
        print(f"[FAIL] {name} :: {detail}")


def json_of(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def data_of(resp: httpx.Response) -> dict:
    d = json_of(resp).get("data")
    return d if isinstance(d, dict) else {}


def code_of(resp: httpx.Response) -> int:
    return int(json_of(resp).get("code", -999))


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    eng_user = f"smoke_eng_{suffix}"
    qual_user = f"smoke_qual_{suffix}"
    password = "smoke123456"
    client = httpx.Client(base_url=BASE_URL, timeout=TIMEOUT)

    try:
        # ---------- 1. 健康检查（免登录） ----------
        r = client.get("/health")
        check("health 免登录且 code=0", r.status_code == 200 and code_of(r) == 0, r)

        # ---------- 2. 未登录访问受保护接口 ----------
        r = client.get("/auth/me")
        check("无 token 访问 /auth/me -> 401 + 1001",
              r.status_code == 401 and code_of(r) == 1001, r)
        r = client.get("/ecn")
        check("无 token 访问 /ecn -> 401 + 1001",
              r.status_code == 401 and code_of(r) == 1001, r)
        r = client.get("/docs/search", params={"q": "abc"})
        check("无 token 访问 /docs/search -> 401",
              r.status_code == 401, r)

        # ---------- 3. 注册 ----------
        r = client.post("/auth/register",
                        json={"username": eng_user, "password": password, "role": "ENGINEER"})
        check("注册工程师 code=0", code_of(r) == 0, r)
        r = client.post("/auth/register",
                        json={"username": eng_user, "password": password, "role": "ENGINEER"})
        check("重复注册 -> 409 + 1006",
              r.status_code == 409 and code_of(r) == 1006, r)
        r = client.post("/auth/register",
                        json={"username": f"smoke_adm_{suffix}", "password": password, "role": "ADMIN"})
        check("注册 ADMIN 被拒 -> 403", r.status_code == 403, r)
        r = client.post("/auth/register", json={"username": "x"})
        check("非法注册（缺口令）-> 422 + 1003",
              r.status_code == 422 and code_of(r) == 1003, r)

        # ---------- 4. 登录 ----------
        r = client.post("/auth/login", json={"username": eng_user, "password": password})
        eng_token = str(data_of(r).get("access_token", ""))
        check("登录返回 access_token", r.status_code == 200 and bool(eng_token), r)
        r = client.post("/auth/login", json={"username": eng_user, "password": "wrong-pass"})
        check("错误口令登录 -> 401", r.status_code == 401, r)

        if not eng_token:
            print("[ABORT] 未取得 token，后续用例无法继续，请确认服务已启动且数据库可用。")
        else:
            H = auth(eng_token)
            r = client.get("/auth/me", headers=H)
            check("带 token /auth/me code=0", code_of(r) == 0, r)
            r = client.get("/auth/me", headers=auth("bad.token.here"))
            check("无效 token -> 401 + 1001",
                  r.status_code == 401 and code_of(r) == 1001, r)

            # ---------- 5. ECN CRUD ----------
            ecn_no = f"SMOKE-{suffix}"
            ecn_payload = {
                "ecn_no": ecn_no, "title": "冒烟测试-普通件",
                "part_no": "P-SMOKE", "part_version": "A",
                "summary": "本地复现用模拟数据", "safety_flag": 0,
            }
            r = client.post("/ecn", headers=H, json=ecn_payload)
            ecn_id = int(data_of(r).get("id", 0))
            check("新增 ECN code=0", code_of(r) == 0 and ecn_id > 0, r)
            r = client.post("/ecn", headers=H, json=ecn_payload)
            check("ecn_no 唯一冲突 -> 409 + 1006",
                  r.status_code == 409 and code_of(r) == 1006, r)
            r = client.get("/ecn", headers=H,
                           params={"part_no": "P-SMOKE", "page": 1, "page_size": 10})
            d = json_of(r).get("data")
            check("ECN 列表分页结构 items/total/page/page_size",
                  code_of(r) == 0 and isinstance(d, dict)
                  and all(k in d for k in ("items", "total", "page", "page_size")), r)
            r = client.get(f"/ecn/{ecn_id}", headers=H)
            check("ECN 详情 code=0", code_of(r) == 0, r)
            r = client.put(f"/ecn/{ecn_id}", headers=H, json={"title": "冒烟测试-改"})
            check("ECN 修改 code=0", code_of(r) == 0, r)

            # ---------- 6. 影响项 CRUD ----------
            def new_item(obj_type: str, ref: str, ev_file: str = "WI_DEMO.pdf",
                         ev_page: str = "12") -> httpx.Response:
                return client.post("/impact-items", headers=H, json={
                    "ecn_id": ecn_id, "object_type": obj_type, "object_ref": ref,
                    "evidence_file": ev_file, "evidence_page": ev_page,
                })

            r = new_item("BOM_NODE", "REF-BOM-1")
            check("新增 BOM_NODE 影响项（带依据）", code_of(r) == 0, r)
            r = new_item("WORK_INSTRUCTION", "REF-WI-1")
            wi_id = int(data_of(r).get("id", 0))
            check("新增 WORK_INSTRUCTION 影响项（带依据）", code_of(r) == 0 and wi_id > 0, r)
            r = new_item("PROCESS_CARD", "REF-NOEV-1", ev_file="", ev_page="")
            noev_id = int(data_of(r).get("id", 0))
            check("新增无依据影响项（草稿态允许暂存）", code_of(r) == 0, r)
            r = client.get("/impact-items", headers=H, params={"ecn_id": ecn_id})
            d = json_of(r).get("data")
            check("影响项列表按 ecn_id 筛选 + 分页",
                  code_of(r) == 0 and isinstance(d, dict) and d.get("total", 0) >= 3, r)
            r = client.post("/impact-items", headers=H,
                            json={"ecn_id": ecn_id, "object_type": "BOM_NODE"})
            check("非法输入（缺 object_ref）-> 422 + 1003",
                  r.status_code == 422 and code_of(r) == 1003, r)
            r = client.put(f"/impact-items/{wi_id}", headers=H, json={"evidence_page": "15"})
            check("修改影响项 code=0", code_of(r) == 0, r)

            # ---------- 7. 业务约束：依据出处 / 必列类型 / 状态机 / 越权 ----------
            r = client.post(f"/ecn/{ecn_id}/submit", headers=H)
            check("submit 含无依据项 -> 1007",
                  r.status_code == 422 and code_of(r) == 1007, r)
            client.delete(f"/impact-items/{noev_id}", headers=H)
            client.delete(f"/impact-items/{wi_id}", headers=H)
            r = client.post(f"/ecn/{ecn_id}/submit", headers=H)
            check("submit 缺 WORK_INSTRUCTION -> 1003",
                  r.status_code == 422 and code_of(r) == 1003, r)
            r = new_item("WORK_INSTRUCTION", "REF-WI-1")
            check("补回作业指导书 code=0", code_of(r) == 0, r)
            r = client.post(f"/ecn/{ecn_id}/submit", headers=H)
            check("submit 通过 -> pending",
                  code_of(r) == 0 and data_of(r).get("status") == "pending", r)
            r = client.post(f"/ecn/{ecn_id}/publish", headers=H)
            check("非法跃迁 pending 直接 publish -> 1005",
                  r.status_code == 409 and code_of(r) == 1005, r)
            r = client.post("/signoffs", headers=H,
                            json={"ecn_id": ecn_id, "role": "QUALITY", "action": "approve"})
            check("越权（工程师签质量）-> 403 + 1002",
                  r.status_code == 403 and code_of(r) == 1002, r)
            r = client.post("/signoffs", headers=H,
                            json={"ecn_id": ecn_id, "role": "ENGINEER",
                                  "action": "approve", "opinion": "同意"})
            check("本人会签确认 code=0", code_of(r) == 0, r)
            r = client.post("/impact-items", headers=H,
                            json={"ecn_id": ecn_id, "object_type": "BOM_NODE",
                                  "object_ref": "REF-LATE", "evidence_file": "a.pdf",
                                  "evidence_page": "1"})
            check("提交后清单不可编辑 -> 1005",
                  r.status_code == 409 and code_of(r) == 1005, r)

            # --- 8. 安全件：四方未齐签不得登记台账（S1 回归 + 1008→1005 改写） ---
            r = client.post("/ecn", headers=H, json={
                "ecn_no": f"SMOKE-S-{suffix}", "title": "安全件冒烟",
                "part_no": "P-S", "safety_flag": 1,
            })
            s_id = int(data_of(r).get("id", 0))
            check("新增安全件 ECN", code_of(r) == 0 and s_id > 0, r)
            for obj_type, ref in (("BOM_NODE", "S-BOM"), ("WORK_INSTRUCTION", "S-WI")):
                client.post("/impact-items", headers=H, json={
                    "ecn_id": s_id, "object_type": obj_type, "object_ref": ref,
                    "evidence_file": "WI_DEMO.pdf", "evidence_page": "8",
                })
            r = client.post(f"/ecn/{s_id}/submit", headers=H)
            check("安全件 submit -> pending", code_of(r) == 0, r)
            r = client.post("/signoffs", headers=H,
                            json={"ecn_id": s_id, "role": "ENGINEER", "action": "approve"})
            check("安全件工程师本人确认 code=0", code_of(r) == 0, r)
            # S1 回归：单人一次 approve 不得把四方会签推进到 signed
            r = client.get(f"/ecn/{s_id}", headers=H)
            check("S1 工程师单人 approve 后 ECN 仍为 pending",
                  data_of(r).get("status") == "pending", r)
            # 改写：四方未齐签仍是 pending，登记台账先被状态机拦 1005（而非 1008）
            r = client.post("/change-logs", headers=H, json={
                "ecn_id": s_id, "action": "登记台账",
                "from_version": "A", "to_version": "B",
            })
            check("安全件未齐签登记台账被拒 -> 1005",
                  r.status_code == 409 and code_of(r) == 1005, r)
            r = client.get("/change-logs", headers=H, params={"ecn_id": s_id})
            check("台账列表分页结构",
                  code_of(r) == 0 and isinstance(json_of(r).get("data"), dict), r)

            # ---------- 9. 会签驳回回流 ----------
            r = client.post("/auth/register",
                            json={"username": qual_user, "password": password, "role": "QUALITY"})
            check("注册质量账号", code_of(r) == 0, r)
            r = client.post("/auth/login", json={"username": qual_user, "password": password})
            qual_token = str(data_of(r).get("access_token", ""))
            if qual_token:
                QH = auth(qual_token)
                r = client.post("/ecn", headers=H, json={
                    "ecn_no": f"SMOKE-R-{suffix}", "title": "驳回冒烟", "part_no": "P-R",
                })
                rj_id = int(data_of(r).get("id", 0))
                for obj_type, ref in (("BOM_NODE", "R-BOM"), ("WORK_INSTRUCTION", "R-WI")):
                    client.post("/impact-items", headers=H, json={
                        "ecn_id": rj_id, "object_type": obj_type, "object_ref": ref,
                        "evidence_file": "WI_DEMO.pdf", "evidence_page": "5",
                    })
                client.post(f"/ecn/{rj_id}/submit", headers=H)
                r = client.post("/signoffs", headers=QH, json={
                    "ecn_id": rj_id, "role": "QUALITY", "action": "reject",
                    "opinion": "依据不足，退回重算",
                })
                check("质量驳回 code=0", code_of(r) == 0, r)
                r = client.get(f"/ecn/{rj_id}", headers=H)
                check("驳回后 ECN 回 draft", data_of(r).get("status") == "draft", r)
                r = client.get("/impact-items", headers=H, params={"ecn_id": rj_id})
                d = json_of(r).get("data")
                sts = [i.get("status") for i in (d or {}).get("items", [])] if isinstance(d, dict) else []
                check("驳回后清单回到可编辑(draft)", len(sts) > 0 and all(s == "draft" for s in sts), r)
                r = client.get("/signoffs", headers=H, params={"ecn_id": rj_id})
                check("会签列表分页结构",
                      code_of(r) == 0 and isinstance(json_of(r).get("data"), dict), r)

            # ---------- 10. 可选：seed 管理员代签被拒 ----------
            r = client.post("/auth/login", json={"username": "admin1", "password": "demo123456"})
            adm_token = str(data_of(r).get("access_token", ""))
            if adm_token:
                r = client.post("/signoffs", headers=auth(adm_token), json={
                    "ecn_id": ecn_id, "role": "ENGINEER", "action": "approve",
                })
                check("管理员代签被拒 -> 403", r.status_code == 403, r)
            else:
                print("[SKIP] 未检测到 seed 管理员账号，跳过代签用例（可先运行 seed.py）")

            # ---------- 11. D5 文档检索：真实 MCP RAG + 依据回链预览 ----------
            # 检索会拉起 MCP server 子进程，可能超过 TIMEOUT=10，单独用 40s 客户端
            rag = httpx.Client(base_url=BASE_URL, timeout=40.0)
            try:
                r = rag.get("/docs/search", headers=H, params={
                    "q": "作业指导书", "part_no": "DEMO-PART-001", "top_k": 3,
                })
                d = data_of(r)
                items = d.get("items") if isinstance(d.get("items"), list) else []
                check("/docs/search code=0 / enabled=True / source=mcp:doc_search",
                      code_of(r) == 0 and d.get("enabled") is True
                      and d.get("source") == "mcp:doc_search", r)
                check("/docs/search 返回真实命中 items>0", len(items) > 0, r)
                check("/docs/search 每条命中 file_name 与 page 均非空",
                      len(items) > 0 and all(
                          str(it.get("file_name", "")).strip()
                          and str(it.get("page", "")).strip()
                          for it in items), r)
                # 用返回条目的实际 file_name / page 再调 preview，验证依据可点开
                rp = rag.get("/docs/preview", headers=H, params={
                    "file_name": items[0].get("file_name") if items else "",
                    "page": items[0].get("page") if items else "",
                })
                dp = data_of(rp)
                check("/docs/preview 返回 text 非空且 simulated=True",
                      code_of(rp) == 0 and bool(str(dp.get("text", "")).strip())
                      and dp.get("simulated") is True, rp)
                # 未登录访问 /docs/preview -> 401
                ru = rag.get("/docs/preview", params={
                    "file_name": "WI-DEMO-PART-001-A.pdf", "page": "P12",
                })
                check("未登录访问 /docs/preview -> 401", ru.status_code == 401, ru)
                # 不存在的依据出处 -> 404
                rn = rag.get("/docs/preview", headers=H, params={
                    "file_name": "NOT-EXIST.pdf", "page": "P999",
                })
                check("不存在的依据出处 /docs/preview -> 404",
                      rn.status_code == 404, rn)
            finally:
                rag.close()

            # ========== 12~18. 缺陷回归（S1/S2/S3/G1/G2/T3 + 完整闭环） ==========

            def make_ready_ecn(tag: str, safety: int = 0) -> int:
                """新建普通 ECN：补两类必列影响项并 submit 到 pending（工程师写）。"""
                rr = client.post("/ecn", headers=H, json={
                    "ecn_no": f"SMOKE-{tag}-{suffix}", "title": f"回归-{tag}",
                    "part_no": f"P-{tag}", "part_version": "A", "safety_flag": safety,
                })
                eid = int(data_of(rr).get("id", 0))
                for obj_type, ref in (("BOM_NODE", f"{tag}-BOM"),
                                      ("WORK_INSTRUCTION", f"{tag}-WI")):
                    client.post("/impact-items", headers=H, json={
                        "ecn_id": eid, "object_type": obj_type, "object_ref": ref,
                        "evidence_file": "WI_DEMO.pdf", "evidence_page": "8",
                    })
                client.post(f"/ecn/{eid}/submit", headers=H)
                return eid

            # 12. 准备三方会签账号（工程师账号为 H / eng_token）
            signer_tokens: dict[str, str] = {}
            for role, uname in (
                ("QUALITY", f"smoke_q2_{suffix}"),
                ("PURCHASE", f"smoke_p2_{suffix}"),
                ("WORKSHOP", f"smoke_w2_{suffix}"),
            ):
                client.post("/auth/register",
                            json={"username": uname, "password": password, "role": role})
                lr = client.post("/auth/login", json={"username": uname, "password": password})
                signer_tokens[role] = str(data_of(lr).get("access_token", ""))
            check("回归: 三方会签账号均取得 token", all(signer_tokens.values()))

            # 13. 完整闭环：工艺 → 质量 → 采购 → 车间 依次 approve
            flow_id = make_ready_ecn("FLOW")
            r = client.get(f"/ecn/{flow_id}", headers=H)
            check("闭环: 新建 ECN 已 submit -> pending",
                  data_of(r).get("status") == "pending", r)
            order = ("ENGINEER", "QUALITY", "PURCHASE", "WORKSHOP")
            after_status: dict[str, str] = {}
            for i, role in enumerate(order):
                tok = eng_token if role == "ENGINEER" else signer_tokens[role]
                rr = client.post("/signoffs", headers=auth(tok), json={
                    "ecn_id": flow_id, "role": role, "action": "approve",
                })
                ge = client.get(f"/ecn/{flow_id}", headers=H)
                after_status[role] = str(data_of(ge).get("status", ""))
                if i < len(order) - 1:
                    check(f"闭环: {role} approve 后仍为 pending（未齐签）",
                          code_of(rr) == 0 and after_status[role] == "pending", rr)
            check("闭环: 第四次(WORKSHOP) approve 后 ECN == signed",
                  after_status["WORKSHOP"] == "signed")
            r = client.post("/change-logs", headers=H, json={
                "ecn_id": flow_id, "action": "登记台账",
                "from_version": "A", "to_version": "B",
            })
            gl = client.get(f"/ecn/{flow_id}", headers=H)
            check("闭环: 登记台账 -> logged",
                  code_of(r) == 0 and data_of(gl).get("status") == "logged", r)
            r = client.post(f"/ecn/{flow_id}/publish", headers=H)
            gp = client.get(f"/ecn/{flow_id}", headers=H)
            check("闭环: 人工发布 -> published",
                  code_of(r) == 0 and data_of(gp).get("status") == "published", r)

            # 14. S2 回归：approve → reject → 重新 submit → approve，留痕不可覆盖
            s2_id = make_ready_ecn("S2")
            r = client.get("/signoffs", headers=H,
                           params={"ecn_id": s2_id, "page_size": 100})
            n0 = int((json_of(r).get("data") or {}).get("total", 0))
            client.post("/signoffs", headers=H, json={
                "ecn_id": s2_id, "role": "ENGINEER", "action": "approve"})
            r = client.post("/signoffs", headers=auth(signer_tokens["QUALITY"]), json={
                "ecn_id": s2_id, "role": "QUALITY", "action": "reject",
                "opinion": "依据不足，退回重算",
            })
            check("S2: 质量驳回 code=0", code_of(r) == 0, r)
            r = client.get(f"/ecn/{s2_id}", headers=H)
            check("S2: 驳回后 ECN 回 draft", data_of(r).get("status") == "draft", r)
            client.post(f"/ecn/{s2_id}/submit", headers=H)
            client.post("/signoffs", headers=H, json={
                "ecn_id": s2_id, "role": "ENGINEER", "action": "approve"})
            r = client.get("/signoffs", headers=H,
                           params={"ecn_id": s2_id, "page_size": 100})
            d2 = json_of(r).get("data") or {}
            n1 = int(d2.get("total", 0))
            statuses = [it.get("status") for it in d2.get("items", [])]
            check("S2: 会签记录数增加（append-only 每次动作新增一行）", n1 > n0, r)
            check("S2: rejected 记录仍可查到（未被覆盖）", "rejected" in statuses, r)
            check("S2: 列表能数出至少 1 次驳回", statuses.count("rejected") >= 1, r)

            # 15. S3 回归：驳回回流后的 draft 带留痕，禁止物理删除
            s3_id = make_ready_ecn("S3")
            client.post("/signoffs", headers=auth(signer_tokens["QUALITY"]), json={
                "ecn_id": s3_id, "role": "QUALITY", "action": "reject",
                "opinion": "退回重算",
            })
            r = client.get(f"/ecn/{s3_id}", headers=H)
            check("S3: 驳回后 ECN 处于 draft", data_of(r).get("status") == "draft", r)
            r = client.delete(f"/ecn/{s3_id}", headers=H)
            check("S3: 带留痕 draft 删除被拒 -> 409 + 1005",
                  r.status_code == 409 and code_of(r) == 1005, r)
            r = client.get("/signoffs", headers=H, params={"ecn_id": s3_id})
            d3 = json_of(r).get("data") or {}
            check("S3: 删除被拒后会签留痕仍可查",
                  code_of(r) == 0 and int(d3.get("total", 0)) >= 1, r)

            # 16. G1 回归：非工艺员不得写（质量账号 POST /ecn、/impact-items 均 403）
            q_tok = signer_tokens["QUALITY"]
            r = client.post("/ecn", headers=auth(q_tok), json={
                "ecn_no": f"SMOKE-G1-{suffix}", "title": "越权写入", "part_no": "P-G1",
            })
            check("G1: 质量账号 POST /ecn -> 403", r.status_code == 403, r)
            r = client.post("/impact-items", headers=auth(q_tok), json={
                "ecn_id": flow_id, "object_type": "BOM_NODE",
                "object_ref": "G1-REF", "evidence_file": "a.pdf", "evidence_page": "1",
            })
            check("G1: 质量账号 POST /impact-items -> 403", r.status_code == 403, r)

            # 17. G2 回归：显式 null 不触发 500（预期 0 或 1003/422，绝不 500）
            r = client.post("/ecn", headers=H, json={
                "ecn_no": f"SMOKE-G2-{suffix}", "title": "G2", "part_no": "P-G2",
            })
            g2_id = int(data_of(r).get("id", 0))
            r = client.put(f"/ecn/{g2_id}", headers=H, json={"title": None})
            check("G2: PUT /ecn/{id} title=null 不返回 500（预期 0 或 1003/422）",
                  r.status_code < 500 and code_of(r) in (0, 1003), r)

            # 18. T3 回归：中文长口令（>72 字节）注册不得 500
            r = client.post("/auth/register", json={
                "username": f"smoke_cn_{suffix}",
                "password": "中文口令" * 10,  # 40 个中文字符 = 120 字节 > 72
                "role": "ENGINEER",
            })
            check("T3: >72 字节中文口令注册 -> 422 + 1003（不 500）",
                  r.status_code == 422 and code_of(r) == 1003, r)
    finally:
        client.close()

    print("-" * 64)
    print(f"冒烟结果：PASS {_pass} / FAIL {_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"[ABORT] 冒烟脚本异常（服务是否已启动、数据库是否可用？）：{exc!r}")
        sys.exit(2)
