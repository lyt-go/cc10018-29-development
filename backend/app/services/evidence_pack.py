"""污染证据包：把已确认的排查记录按评价海域收进一份可随报告签发的材料。

规则：
- 包内只能收录报告评价海域内的记录；跨区域提交一律拦截并说明来源海域。
- 只有「已确认」的排查来源能成为正式依据，未确认项进入待办、不混入正式附件。
- 包在创建时冻结一份排查快照（档案号 + 版本 + 字段 + 内容哈希）；
  签发前若来源发生迟到更正，原包判为过期，必须重新打包。
- 已签发包不可变，按原收录版本与下载编号重复下载；补报后另行生成新材料。
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import threading
import time
from datetime import datetime
from typing import Any

from app.services import service_for
from app.store import store

CONFIRMED = "已确认"
REPORT_MODULE = "assessment_report"
SOURCE_MODULE = "pollution_source"

STATUS_PACKING = "打包中"
STATUS_READY = "已就绪"
STATUS_STALE = "已过期"
STATUS_ISSUED = "已签发"

EVIDENCE_FIELDS = ["排查区域", "污染类型", "疑似来源", "污染程度", "排查人员", "排查日期"]
CSV_COLUMNS = [
    "包号", "下载编号", "报告标题", "评价海域", "档案号", "收录版本",
    "排查区域", "污染类型", "疑似来源", "污染程度", "排查人员", "排查日期", "收录状态",
]


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _process_seconds() -> float:
    """模拟打包处理耗时，便于复现「处理中来源被更正」的场景。"""
    try:
        return max(0.0, float(os.environ.get("EVIDENCE_PACK_PROCESS_SECONDS", "2")))
    except ValueError:
        return 2.0


def _area_matches(report_area: str, source_area: str) -> bool:
    """海域匹配：完全相同或互相包含（如「东海」与「东海污染区」）。"""
    left = str(report_area or "").strip()
    right = str(source_area or "").strip()
    if not left or not right:
        return False
    return left == right or left in right or right in left


def _source_view(row: dict[str, Any]) -> dict[str, Any]:
    view = {
        "source_id": row.get("id"),
        "档案号": row.get("档案号"),
        "版本": int(row.get("版本", 1)),
        "status": row.get("status"),
        "排查状态": row.get("排查状态"),
    }
    for field in EVIDENCE_FIELDS:
        view[field] = row.get(field, "")
    return view


def _csv_for(pack: dict[str, Any]) -> str:
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for item in pack["evidence"]:
        writer.writerow([
            pack["包号"], pack["下载编号"], pack["report_title"], pack["report_area"],
            item["档案号"], f"v{item['版本']}",
            *(item.get(field, "") for field in EVIDENCE_FIELDS),
            "已确认",
        ])
    return output.getvalue()


class EvidencePackService:
    def __init__(self) -> None:
        self._packs: list[dict[str, Any]] = []
        self._seq = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 基础读取
    def _sources(self) -> list[dict[str, Any]]:
        service = service_for(SOURCE_MODULE)
        assert service is not None
        rows, _ = service.list_entries(page=1, size=1_000_000)
        return rows

    def _source(self, source_id: int) -> dict[str, Any] | None:
        for row in self._sources():
            if int(row.get("id", 0)) == int(source_id):
                return row
        return None

    def _report(self, report_id: int) -> dict[str, Any] | None:
        return store.find(REPORT_MODULE, int(report_id))

    def _report_summary(self, report: dict[str, Any]) -> dict[str, Any]:
        keys = ["id", "报告标题", "监测周期", "评价海域", "环境等级", "报告状态", "status"]
        return {key: report.get(key) for key in keys}

    def _pack_summary(self, pack: dict[str, Any]) -> dict[str, Any]:
        self._finalize(pack)
        return {
            "id": pack["id"],
            "包号": pack["包号"],
            "下载编号": pack["下载编号"],
            "report_id": pack["report_id"],
            "report_title": pack["report_title"],
            "report_area": pack["report_area"],
            "status": pack["status"],
            "created_at": pack["created_at"],
            "created_by": pack["created_by"],
            "ready_at": pack.get("ready_at"),
            "issued_at": pack.get("issued_at"),
            "evidence_count": len(pack["evidence"]),
            "pending_count": len(pack.get("pending_tasks", [])),
            "can_issue": pack["status"] == STATUS_READY,
            "stale_sources": pack.get("stale_sources", []),
            "download_identity": pack.get("download_identity"),
            "supersedes": pack.get("supersedes"),
        }

    def _issued_packs(self, report_id: int) -> list[dict[str, Any]]:
        return [
            pack for pack in self._packs
            if pack["report_id"] == int(report_id) and pack["status"] == STATUS_ISSUED
        ]

    def _previous_valid(self, report_id: int, exclude_id: int | None = None) -> dict[str, Any] | None:
        issued = [p for p in self._issued_packs(report_id) if p["id"] != exclude_id]
        if not issued:
            return None
        latest = max(issued, key=lambda p: p["id"])
        return self._pack_summary(latest)

    # ------------------------------------------------------------------ 校验
    def _categorize(
        self, report: dict[str, Any], source_ids: list[int] | None
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        """把候选来源分成 可收录 / 跨区域拦截 / 未确认待办 三类。"""
        area = str(report.get("评价海域", ""))
        rows = self._sources()
        # None 表示「该海域全部来源」；显式传入空列表表示没有勾选任何来源
        if source_ids is not None:
            wanted = {int(item) for item in source_ids}
            rows = [row for row in rows if int(row.get("id", 0)) in wanted]

        usable: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        for row in rows:
            view = _source_view(row)
            source_area = str(row.get("排查区域", ""))
            if not _area_matches(area, source_area):
                rejected.append({
                    **view,
                    "reason": f"来源海域为{source_area or '未填写'}，与报告评价海域{area}不一致",
                    "source_area": source_area,
                })
                continue
            if row.get("status") != CONFIRMED:
                pending.append({
                    **view,
                    "reason": f"排查状态为{row.get('status') or '未确认'}，未确认来源只能留待办",
                })
                continue
            if not str(row.get("疑似来源") or "").strip():
                pending.append({**view, "reason": "疑似来源为空，尚不能作为正式依据"})
                continue
            usable.append(view)
        return usable, rejected, pending

    def _stale_reasons(self, pack: dict[str, Any]) -> list[dict[str, Any]]:
        """对比包内快照与当前排查版本，返回需要重做的来源。"""
        stale: list[dict[str, Any]] = []
        for item in pack["evidence"]:
            current = self._source(int(item["source_id"]))
            if current is None:
                stale.append({
                    "source_id": item["source_id"], "档案号": item["档案号"],
                    "reason": "排查记录已不存在或已归档",
                })
                continue
            problems: list[str] = []
            current_version = int(current.get("版本", 1))
            if current_version != int(item["版本"]):
                problems.append(f"来源已从 v{item['版本']} 更正至 v{current_version}")
            if current.get("status") != CONFIRMED:
                problems.append(f"来源状态已变为{current.get('status')}")
            for field in ("排查区域", "污染类型", "疑似来源"):
                if str(current.get(field) or "") != str(item.get(field) or ""):
                    problems.append(f"{field}已变更")
            if not _area_matches(pack["report_area"], str(current.get("排查区域", ""))):
                problems.append(f"来源海域已变为{current.get('排查区域')}")
            if problems:
                stale.append({
                    "source_id": item["source_id"],
                    "档案号": item["档案号"],
                    "收录版本": item["版本"],
                    "当前版本": current_version,
                    "reason": "；".join(problems),
                })
        return stale

    def _finalize(self, pack: dict[str, Any]) -> dict[str, Any]:
        """推进打包状态：来源一旦在打包期间被更正，当场判为过期；否则处理后转就绪。"""
        if pack["status"] != STATUS_PACKING:
            return pack
        # 快照在创建时就已冻结，迟到更正不会因为还在处理中就变得可用
        stale = self._stale_reasons(pack)
        if stale:
            pack["status"] = STATUS_STALE
            pack["stale_sources"] = stale
            pack["stale_at"] = _now()
            return pack
        if time.monotonic() < pack["_ready_at_monotonic"]:
            return pack
        pack["status"] = STATUS_READY
        pack["ready_at"] = _now()
        return pack

    def _issue_blockers(self, pack: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
        """返回阻塞签发的说明与仍待补齐的来源。"""
        blockers: list[str] = []
        missing: list[dict[str, Any]] = []

        if pack["status"] == STATUS_PACKING:
            blockers.append("证据包仍在打包处理中，需等待处理完成后再签发")
        elif pack["status"] == STATUS_STALE:
            blockers.append("打包期间来源出现更正，原包已过期，需要按最新确认版本重新打包")
            missing.extend(pack.get("stale_sources", []))
        elif pack["status"] == STATUS_ISSUED:
            blockers.append("证据包已签发，不能重复改变其证据集合")
            # 已签发包不可变：后续来源更正不影响既有附件，也不再次判过期
            return blockers, missing
        if not pack["evidence"]:
            blockers.append("证据包没有收录任何已确认来源")

        # 即使状态为就绪，也在签发瞬间再核对一次实时数据
        stale = self._stale_reasons(pack)
        if stale and pack["status"] != STATUS_STALE:
            pack["status"] = STATUS_STALE
            pack["stale_sources"] = stale
            pack["stale_at"] = _now()
            blockers.append("签发校验发现来源已更正，原包需要重新打包")
        for item in stale:
            if not any(m.get("source_id") == item.get("source_id") for m in missing):
                missing.append(item)

        # 报告评价海域内仍未收录的已确认来源，提示补齐
        report = self._report(pack["report_id"])
        if report is not None:
            captured = {int(item["source_id"]) for item in pack["evidence"]}
            for row in self._sources():
                if int(row.get("id", 0)) in captured:
                    continue
                if row.get("status") != CONFIRMED:
                    continue
                if _area_matches(str(report.get("评价海域", "")), str(row.get("排查区域", ""))):
                    missing.append({
                        "source_id": row.get("id"),
                        "档案号": row.get("档案号"),
                        "reason": "该评价海域内已确认来源尚未收录，可补齐后重新打包",
                    })
        return blockers, missing

    # ------------------------------------------------------------------ 对外接口
    def preview(self, report_id: int, source_ids: list[int] | None = None) -> dict[str, Any]:
        report = self._report(report_id)
        if report is None:
            return {"ok": False, "message": f"报告档案 {report_id} 不存在或已归档"}
        usable, rejected, pending = self._categorize(report, source_ids)
        message = "可以打包"
        if rejected:
            message = "存在跨区域来源，正式附件已拦截，请先移除后再打包"
        elif not usable:
            message = "该评价海域没有可收录的已确认来源"
        return {
            "ok": not rejected and bool(usable),
            "message": message,
            "report": self._report_summary(report),
            "usable": usable,
            "rejected": rejected,
            "pending": pending,
            "summary": {
                "usable_count": len(usable),
                "rejected_count": len(rejected),
                "pending_count": len(pending),
            },
        }

    def create(
        self,
        report_id: int,
        source_ids: list[int] | None = None,
        *,
        created_by: str = "报告员",
    ) -> dict[str, Any]:
        report = self._report(report_id)
        if report is None:
            return {"ok": False, "message": f"报告档案 {report_id} 不存在或已归档"}

        usable, rejected, pending = self._categorize(report, source_ids)
        if rejected:
            detail = "；".join(
                f"{item.get('档案号') or item['source_id']}（{item['reason']}）" for item in rejected
            )
            return {
                "ok": False,
                "message": f"跨区域来源不能作为正式附件：{detail}",
                "rejected": rejected,
                "pending": pending,
                "report": self._report_summary(report),
                "previous_valid_pack": self._previous_valid(report_id),
            }
        if not usable:
            return {
                "ok": False,
                "message": "该评价海域没有可收录的已确认来源，未确认项只能留待办",
                "rejected": [],
                "pending": pending,
                "report": self._report_summary(report),
                "previous_valid_pack": self._previous_valid(report_id),
            }

        with self._lock:
            self._seq += 1
            seq = self._seq
            year = datetime.now().year
            pack = {
                "id": seq,
                "包号": f"EP-{year}-{seq:04d}",
                "下载编号": f"EV-{year}-{seq:04d}",
                "report_id": int(report_id),
                "report_title": report.get("报告标题"),
                "report_area": report.get("评价海域"),
                "status": STATUS_PACKING,
                "created_at": _now(),
                "created_by": created_by,
                "evidence": [
                    {
                        "source_id": item["source_id"],
                        "档案号": item["档案号"],
                        "版本": item["版本"],
                        **{field: item.get(field, "") for field in EVIDENCE_FIELDS},
                    }
                    for item in usable
                ],
                "pending_tasks": pending,
                "stale_sources": [],
                "supersedes": self._latest_pack_id(report_id),
                "_ready_at_monotonic": time.monotonic() + _process_seconds(),
            }
            pack["content"] = _csv_for(pack)
            pack["content_sha256"] = hashlib.sha256(pack["content"].encode("utf-8")).hexdigest()
            self._packs.append(pack)
            summary = self._pack_summary(pack)

        pending_note = f"，{len(pending)} 项未确认来源已留待办" if pending else ""
        return {
            "ok": True,
            "message": f"证据包 {pack['包号']} 已发起打包{pending_note}",
            "pack": summary,
            "pending": pending,
            "report": self._report_summary(report),
        }

    def _latest_pack_id(self, report_id: int) -> int | None:
        packs = [p for p in self._packs if p["report_id"] == int(report_id)]
        return max((p["id"] for p in packs), default=None)

    def list_packs(self, report_id: int | None = None) -> list[dict[str, Any]]:
        rows = self._packs
        if report_id is not None:
            rows = [p for p in rows if p["report_id"] == int(report_id)]
        return [self._pack_summary(p) for p in sorted(rows, key=lambda p: p["id"], reverse=True)]

    def get(self, pack_id: int) -> dict[str, Any] | None:
        for pack in self._packs:
            if pack["id"] == int(pack_id):
                return pack
        return None

    def detail(self, pack_id: int) -> dict[str, Any]:
        pack = self.get(pack_id)
        if pack is None:
            return {"ok": False, "message": f"证据包 {pack_id} 不存在"}
        self._finalize(pack)
        blockers, missing = self._issue_blockers(pack)
        status = pack["status"]
        if status == STATUS_ISSUED:
            decision = "issued"
            answer = "原包已签发，证据集合与下载身份已固定，可按下载编号重复下载"
            blockers = []
        elif blockers:
            decision = "rebuild" if status in (STATUS_STALE, STATUS_READY) else "wait"
            answer = "原包需要重新打包后才能签发" if decision == "rebuild" else "原包仍在打包处理中，暂不能签发"
        else:
            decision = "issue"
            answer = "原包可以继续签发"

        return {
            "ok": True,
            "pack": self._pack_summary(pack),
            "evidence": pack["evidence"],
            "pending": pack.get("pending_tasks", []),
            "blockers": blockers,
            "missing_sources": missing,
            "decision": decision,
            "answer": answer,
            "previous_valid_pack": self._previous_valid(pack["report_id"], exclude_id=pack["id"]),
            "report": self._report_summary(self._report(pack["report_id"]) or {}),
            "expected_download_no": pack["下载编号"],
        }

    def issue(self, pack_id: int, download_no: str, *, operator: str = "签发人") -> dict[str, Any]:
        pack = self.get(pack_id)
        if pack is None:
            return {"ok": False, "message": f"证据包 {pack_id} 不存在", "decision": "missing"}

        expected = pack["下载编号"]
        supplied = str(download_no or "").strip()

        # 幂等：已签发的包，拿着同一编号再来，返回同一份固定结果
        if pack["status"] == STATUS_ISSUED:
            if supplied == expected:
                return {
                    "ok": True,
                    "message": f"证据包 {pack['包号']} 已签发，返回原签发结果",
                    "idempotent": True,
                    "pack": self._pack_summary(pack),
                    "download_identity": pack.get("download_identity"),
                    "previous_valid_pack": self._previous_valid(pack["report_id"], exclude_id=pack["id"]),
                }
            return {
                "ok": False,
                "message": f"下载编号 {supplied} 与已签发证据包 {pack['包号']} 的编号 {expected} 不一致",
                "decision": "mismatch",
                "expected_download_no": expected,
                "pack": self._pack_summary(pack),
            }

        if supplied and supplied != expected:
            return {
                "ok": False,
                "message": f"下载编号 {supplied} 不属于证据包 {pack['包号']}，应为 {expected}",
                "decision": "mismatch",
                "expected_download_no": expected,
                "pack": self._pack_summary(pack),
                "previous_valid_pack": self._previous_valid(pack["report_id"], exclude_id=pack["id"]),
            }

        self._finalize(pack)
        blockers, missing = self._issue_blockers(pack)
        if blockers:
            decision = "wait" if pack["status"] == STATUS_PACKING else "rebuild"
            return {
                "ok": False,
                "message": blockers[0],
                "decision": decision,
                "blockers": blockers,
                "missing_sources": missing,
                "pack": self._pack_summary(pack),
                "previous_valid_pack": self._previous_valid(pack["report_id"], exclude_id=pack["id"]),
                "expected_download_no": expected,
            }

        with self._lock:
            pack["status"] = STATUS_ISSUED
            pack["issued_at"] = _now()
            pack["issued_by"] = operator
            # 签发即固定：证据集合来自冻结快照，下载身份绑定编号与内容哈希
            pack["download_identity"] = {
                "download_no": expected,
                "content_sha256": pack["content_sha256"],
                "evidence_count": len(pack["evidence"]),
                "report_id": pack["report_id"],
                "frozen_at": pack["issued_at"],
            }
            pack["frozen_evidence"] = [
                {"档案号": item["档案号"], "版本": item["版本"]} for item in pack["evidence"]
            ]

        return {
            "ok": True,
            "message": f"证据包 {pack['包号']} 已签发，固定 {len(pack['evidence'])} 条已确认来源",
            "decision": "issued",
            "pack": self._pack_summary(pack),
            "download_identity": pack["download_identity"],
            "previous_valid_pack": self._previous_valid(pack["report_id"], exclude_id=pack["id"]),
        }

    # ------------------------------------------------------------------ 下载
    def issued_downloads(self, report_id: int | None = None) -> list[dict[str, Any]]:
        rows = [p for p in self._packs if p["status"] == STATUS_ISSUED]
        if report_id is not None:
            rows = [p for p in rows if p["report_id"] == int(report_id)]
        rows.sort(key=lambda p: p["id"], reverse=True)
        result = []
        for pack in rows:
            identity = pack.get("download_identity") or {}
            result.append({
                "id": pack["id"],
                "包号": pack["包号"],
                "下载编号": pack["下载编号"],
                "report_id": pack["report_id"],
                "report_title": pack["report_title"],
                "report_area": pack["report_area"],
                "issued_at": pack.get("issued_at"),
                "issued_by": pack.get("issued_by"),
                "evidence_count": identity.get("evidence_count"),
                "content_sha256": identity.get("content_sha256"),
                "frozen_evidence": pack.get("frozen_evidence", []),
            })
        return result

    def download(self, download_no: str) -> dict[str, Any] | None:
        for pack in self._packs:
            if pack["下载编号"] != str(download_no).strip():
                continue
            if pack["status"] != STATUS_ISSUED:
                return {
                    "ok": False,
                    "message": f"证据包 {pack['包号']} 尚未签发，不能作为正式附件下载",
                    "pack": self._pack_summary(pack),
                }
            return {
                "ok": True,
                "pack": self._pack_summary(pack),
                "filename": f"{pack['下载编号']}.csv",
                "content": pack["content"],
                "content_sha256": pack["content_sha256"],
                "download_identity": pack.get("download_identity"),
                "frozen_evidence": pack.get("frozen_evidence", []),
            }
        return None

    def report_bundle(self, report_id: int) -> dict[str, Any]:
        report = self._report(report_id)
        if report is None:
            return {"ok": False, "message": f"报告档案 {report_id} 不存在或已归档"}

        area = str(report.get("评价海域", ""))
        confirmed: list[dict[str, Any]] = []
        waiting: list[dict[str, Any]] = []
        for row in self._sources():
            if not _area_matches(area, str(row.get("排查区域", ""))):
                continue
            view = _source_view(row)
            if row.get("status") == CONFIRMED and str(row.get("疑似来源") or "").strip():
                confirmed.append(view)
            else:
                waiting.append({
                    **view,
                    "reason": f"排查状态为{row.get('status') or '未确认'}，需确认后才能作为正式依据",
                })

        packs = self.list_packs(report_id)
        # 以最新一版包为准：它可能是待签、过期或已签发；
        # 若它已过期，详情会同时带出上一份有效包。
        latest = packs[0] if packs else None
        latest_detail = None
        if latest is not None:
            latest_detail = self.detail(latest["id"])
        previous = None
        issued = self.issued_downloads(report_id)
        if issued:
            previous = issued[0]

        return {
            "ok": True,
            "report": self._report_summary(report),
            "confirmed_sources": confirmed,
            "pending_sources": waiting,
            "packs": packs,
            "latest_pack": latest,
            "latest_detail": latest_detail,
            "previous_valid_pack": previous,
            "issued_downloads": issued,
        }


evidence_pack_service = EvidencePackService()
