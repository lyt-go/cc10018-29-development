"""污染证据包全链路集成测试。

覆盖：跨区域拦截、未确认留待办、打包期间迟到更正导致过期、签发身份固定、
已签发按原版本重下载、报告详情关联与上一份有效包。
"""
from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_state():
    """每个用例重置证据包与排查来源，避免共享内存状态互相污染。"""
    from app.services import evidence_pack

    original_packs = list(evidence_pack.evidence_pack_service._packs)
    original_seq = evidence_pack.evidence_pack_service._seq
    source_rows = [dict(row) for row in store.rows("pollution_source")]
    evidence_pack.evidence_pack_service._packs.clear()
    evidence_pack.evidence_pack_service._seq = 0
    yield
    evidence_pack.evidence_pack_service._packs[:] = original_packs
    evidence_pack.evidence_pack_service._seq = original_seq
    store.rows("pollution_source")[:] = source_rows


@pytest.fixture(autouse=True)
def fast_packing(monkeypatch):
    monkeypatch.setenv("EVIDENCE_PACK_PROCESS_SECONDS", "0")


def test_report_evidence_bundle_lists_confirmed_and_pending():
    resp = client.get("/api/assessment_report/1/evidence")
    assert resp.status_code == 200
    data = resp.json()
    assert data["report"]["评价海域"] == "黄海"
    archive_nos = {item["档案号"] for item in data["confirmed_sources"]}
    assert {"PS-2026-0001", "PS-2026-0005"} <= archive_nos
    # 已提交但未确认的油类污染只能进待办
    pending_ids = {item["source_id"] for item in data["pending_sources"]}
    assert 3 in pending_ids
    # 跨区域的东海来源不出现在黄海报告的候选里
    assert all(item["排查区域"] != "东海污染区" for item in data["confirmed_sources"])


def test_cross_area_source_is_blocked_with_area_reason():
    resp = client.get(
        "/api/evidence-packs/preview",
        params=[("report_id", 1), ("source_id", 1), ("source_id", 2)],
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is False
    assert data["summary"]["rejected_count"] == 1
    rejected = data["rejected"][0]
    assert rejected["档案号"] == "PS-2026-0002"
    assert "东海污染区" in rejected["reason"]

    create = client.post(
        "/api/evidence-packs",
        json={"report_id": 1, "source_ids": [1, 2]},
    )
    assert create.status_code == 200
    assert create.json()["ok"] is False
    assert "PS-2026-0002" in create.json()["message"]


def test_unconfirmed_sources_stay_pending_not_in_attachment():
    created = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 3]}).json()
    assert created["ok"] is True
    pack = created["pack"]
    assert pack["evidence_count"] == 1
    assert pack["pending_count"] == 1

    detail = client.get(f"/api/evidence-packs/{pack['id']}").json()
    assert {item["档案号"] for item in detail["evidence"]} == {"PS-2026-0001"}
    assert detail["pending"][0]["档案号"] == "PS-2026-0003"


def test_late_correction_invalidates_pack_and_blocks_issue():
    pack = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    pack_id = pack["id"]
    download_no = pack["下载编号"]

    # 打包处理中更正第 2 个来源
    correction = client.post(
        "/api/pollution_source/5/corrections",
        json={"values": {"疑似来源": "农业面源与径流"}},
    )
    assert correction.status_code == 200
    assert correction.json()["version"] == 2
    assert correction.json()["archive_no"] == "PS-2026-0005"

    detail = client.get(f"/api/evidence-packs/{pack_id}").json()
    assert detail["pack"]["status"] == "已过期"
    assert detail["decision"] == "rebuild"
    assert detail["answer"].startswith("原包需要重新打包")
    stale_ids = {item["档案号"] for item in detail["missing_sources"]}
    assert "PS-2026-0005" in stale_ids

    # 签发人拿已有下载编号提交，被拦截并返回仍待补齐来源
    issue = client.post(
        f"/api/evidence-packs/{pack_id}/issue",
        json={"download_no": download_no},
    ).json()
    assert issue["ok"] is False
    assert issue["decision"] == "rebuild"
    assert any(item.get("档案号") == "PS-2026-0005" for item in issue["missing_sources"])


def test_issue_freezes_identity_and_allows_repeat_download():
    pack = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    pack_id = pack["id"]
    download_no = pack["下载编号"]

    issue = client.post(
        f"/api/evidence-packs/{pack_id}/issue",
        json={"download_no": download_no, "operator": "签发人甲"},
    ).json()
    assert issue["ok"] is True
    identity = issue["download_identity"]
    assert identity["download_no"] == download_no
    assert identity["evidence_count"] == 2

    # 补报更正后，已签发附件仍按原收录版本可下载，内容逐字节固定
    client.post("/api/pollution_source/1/corrections", json={"values": {"污染程度": "严重"}})

    first = client.get(f"/api/evidence-packs/downloads/{download_no}/file")
    second = client.get(f"/api/evidence-packs/downloads/{download_no}/file")
    assert first.status_code == 200
    assert first.content == second.content
    assert hashlib.sha256(first.content).hexdigest() == identity["content_sha256"]
    text = first.content.decode("utf-8-sig")
    assert "PS-2026-0001" in text and "v1" in text

    # 已签发的包用同一编号重试是幂等的，不会改变固定集合
    again = client.post(
        f"/api/evidence-packs/{pack_id}/issue",
        json={"download_no": download_no},
    ).json()
    assert again["ok"] is True
    assert again["idempotent"] is True
    assert again["download_identity"]["content_sha256"] == identity["content_sha256"]

    # 再次打开详情也不能因为来源被更正而把已签发包判为过期
    reopened = client.get(f"/api/evidence-packs/{pack_id}").json()
    assert reopened["pack"]["status"] == "已签发"
    assert reopened["decision"] == "issued"
    assert reopened["blockers"] == []
    assert {(item["档案号"], item["版本"]) for item in reopened["evidence"]} == {
        ("PS-2026-0001", 1), ("PS-2026-0005", 1),
    }

    # 编号不一致要拒绝
    mismatch = client.post(
        f"/api/evidence-packs/{pack_id}/issue",
        json={"download_no": "EV-2099-9999"},
    ).json()
    assert mismatch["ok"] is False
    assert mismatch["decision"] == "mismatch"


def test_rebuild_keeps_previous_issued_pack_visible():
    first = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    issued = client.post(
        f"/api/evidence-packs/{first['id']}/issue",
        json={"download_no": first["下载编号"]},
    ).json()
    assert issued["ok"] is True

    client.post("/api/pollution_source/5/corrections", json={"values": {"污染程度": "中等"}})
    second = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    assert second["supersedes"] == first["id"]

    detail = client.get(f"/api/evidence-packs/{second['id']}").json()
    assert detail["previous_valid_pack"]["下载编号"] == first["下载编号"]
    assert detail["previous_valid_pack"]["evidence_count"] == 2

    bundle = client.get("/api/assessment_report/1/evidence").json()
    download_nos = {item["下载编号"] for item in bundle["issued_downloads"]}
    assert first["下载编号"] in download_nos
    assert bundle["previous_valid_pack"]["下载编号"] == first["下载编号"]


def test_issued_template_contains_only_report_area_confirmed_sources():
    resp = client.get("/api/assessment_report/1/evidence/template")
    assert resp.status_code == 200
    text = resp.content.decode("utf-8-sig")
    assert "PS-2026-0001" in text
    assert "PS-2026-0005" in text
    # 跨区域和未确认记录都不进模板
    assert "PS-2026-0002" not in text
    assert "PS-2026-0003" not in text


def test_empty_selection_is_rejected_not_silently_expanded():
    created = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": []}).json()
    assert created["ok"] is False
    assert "没有可收录" in created["message"]


def test_partial_correction_rebuild_reports_that_source_only():
    pack = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    client.post("/api/pollution_source/1/corrections", json={"values": {"污染程度": "严重"}})
    detail = client.get(f"/api/evidence-packs/{pack['id']}").json()
    assert detail["decision"] == "rebuild"
    stale = [item["档案号"] for item in detail["missing_sources"] if item.get("收录版本")]
    assert stale == ["PS-2026-0001"]


def test_report_bundle_falls_back_to_issued_pack():
    pack = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    client.post(f"/api/evidence-packs/{pack['id']}/issue", json={"download_no": pack["下载编号"]})
    bundle = client.get("/api/assessment_report/1/evidence").json()
    assert bundle["latest_pack"]["status"] == "已签发"
    assert bundle["latest_detail"]["decision"] == "issued"
    assert bundle["latest_detail"]["pack"]["download_identity"]["download_no"] == pack["下载编号"]


def test_report_bundle_prefers_newest_pack_over_older_issued():
    first = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    client.post(f"/api/evidence-packs/{first['id']}/issue", json={"download_no": first["下载编号"]})
    # 补报后另起新包：新包打包中，详情应以新包为准并带出上一份有效包
    second = client.post("/api/evidence-packs", json={"report_id": 1, "source_ids": [1, 5]}).json()["pack"]
    bundle = client.get("/api/assessment_report/1/evidence").json()
    assert bundle["latest_pack"]["下载编号"] == second["下载编号"]
    assert bundle["latest_detail"]["pack"]["下载编号"] == second["下载编号"]
    assert bundle["previous_valid_pack"]["下载编号"] == first["下载编号"]
