"""污染证据包接口：排查档案、更正、打包、签发、下载与报告关联。

路由按固定前缀注册，需在通用资源路由之前挂载，避免 /api/{module}/{entry_id}
把 /api/evidence-packs/... 抢先匹配。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services import service_for
from app.services.evidence_pack import CSV_COLUMNS, EVIDENCE_FIELDS, evidence_pack_service

router = APIRouter(prefix="/api", tags=["污染证据包"])


class CorrectionPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    operator: str | None = None


class PackCreatePayload(BaseModel):
    report_id: int
    source_ids: list[int] | None = None
    created_by: str | None = None


class IssuePayload(BaseModel):
    download_no: str
    operator: str | None = None


def _source_service():
    service = service_for("pollution_source")
    if service is None:
        raise HTTPException(status_code=404, detail="污染源排查模块未注册")
    return service


# ---------------------------------------------------------------- 排查来源
@router.get("/pollution_source/{entry_id}/evidence-profile")
def pollution_evidence_profile(entry_id: int) -> dict[str, Any]:
    """单条排查记录的证据档案：档案号、版本、可收录到哪些评价海域。"""
    service = _source_service()
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"排查记录 {entry_id} 不存在或已归档")
    return {
        "ok": True,
        "source": entry,
        "confirmed": entry.get("status") == "已确认" and bool(str(entry.get("疑似来源") or "").strip()),
        "version": int(entry.get("版本", 1)),
        "archive_no": entry.get("档案号"),
        "issuable_fields": ["档案号", "版本", *EVIDENCE_FIELDS],
    }


@router.post("/pollution_source/{entry_id}/corrections")
def correct_pollution_source(entry_id: int, payload: CorrectionPayload) -> dict[str, Any]:
    """登记迟到更正：档案号不变，版本 +1。"""
    service = _source_service()  # type: ignore[assignment]
    entry, message = service.correct(entry_id, payload.values)  # type: ignore[attr-defined]
    if entry is None:
        return {"ok": False, "message": message, "entry": None}
    return {
        "ok": True,
        "message": message,
        "entry": entry,
        "version": int(entry.get("版本", 1)),
        "archive_no": entry.get("档案号"),
    }


# ---------------------------------------------------------------- 证据包
@router.get("/evidence-packs")
def list_evidence_packs(report_id: int | None = Query(default=None)) -> dict[str, Any]:
    packs = evidence_pack_service.list_packs(report_id)
    return {"ok": True, "items": packs, "total": len(packs)}


@router.get("/evidence-packs/preview")
def preview_evidence_pack(
    report_id: int = Query(...),
    source_id: list[int] | None = Query(default=None, description="待收录的排查记录，可重复"),
) -> dict[str, Any]:
    return evidence_pack_service.preview(report_id, source_id)


@router.post("/evidence-packs")
def create_evidence_pack(payload: PackCreatePayload) -> dict[str, Any]:
    return evidence_pack_service.create(
        payload.report_id,
        payload.source_ids,
        created_by=payload.created_by or "报告员",
    )


@router.get("/evidence-packs/downloads")
def list_issued_downloads(report_id: int | None = Query(default=None)) -> dict[str, Any]:
    """已签发附件的下载登记簿；报告详情用它回溯上一份有效包。"""
    items = evidence_pack_service.issued_downloads(report_id)
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/evidence-packs/downloads/{download_no}")
def get_issued_download(download_no: str) -> dict[str, Any]:
    result = evidence_pack_service.download(download_no)
    if result is None:
        raise HTTPException(status_code=404, detail=f"下载编号 {download_no} 不存在")
    if not result.get("ok"):
        return result
    return result


@router.get("/evidence-packs/downloads/{download_no}/file")
def download_issued_file(download_no: str) -> StreamingResponse:
    """按原收录版本重新下载已签发附件，内容与签发时逐字节一致。"""
    result = evidence_pack_service.download(download_no)
    if result is None:
        raise HTTPException(status_code=404, detail=f"下载编号 {download_no} 不存在")
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("message"))
    return StreamingResponse(
        iter([result["content"]]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{result["filename"]}"',
            "X-Evidence-SHA256": result["content_sha256"],
        },
    )


@router.get("/evidence-packs/{pack_id}")
def get_evidence_pack(pack_id: int) -> dict[str, Any]:
    """回答原包能否继续签发、需要重做还是已签发，并给出仍待补齐的来源。"""
    return evidence_pack_service.detail(pack_id)


@router.post("/evidence-packs/{pack_id}/issue")
def issue_evidence_pack(pack_id: int, payload: IssuePayload) -> dict[str, Any]:
    return evidence_pack_service.issue(
        pack_id,
        payload.download_no,
        operator=payload.operator or "签发人",
    )


# ---------------------------------------------------------------- 报告关联
@router.get("/assessment_report/{report_id}/evidence")
def report_evidence_bundle(report_id: int) -> dict[str, Any]:
    """评价报告详情：关联污染证据包，核对确认记录与档案号。"""
    result = evidence_pack_service.report_bundle(report_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.get("/assessment_report/{report_id}/evidence/template")
def report_evidence_template(report_id: int) -> StreamingResponse:
    """按报告评价海域生成证据包 CSV 模板（仅已确认来源）。"""
    result = evidence_pack_service.report_bundle(report_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    report = result["report"]
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["报告编号", "报告标题", "评价海域", *CSV_COLUMNS])
    for item in result["confirmed_sources"]:
        writer.writerow([
            report.get("id"), report.get("报告标题"), report.get("评价海域"),
            "", "", report.get("报告标题"), report.get("评价海域"),
            item.get("档案号"), f"v{item.get('版本')}",
            *(item.get(field, "") for field in EVIDENCE_FIELDS),
            "已确认",
        ])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="report-{report_id}-evidence-template.csv"'},
    )
