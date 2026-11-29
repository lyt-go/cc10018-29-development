"""污染源排查领域服务：在通用骨架之上补齐证据链路需要的档案号与版本。

档案号（如 PS-2026-0001）在记录首次进入系统时固定下来，后续更正只升版本、
不改档案号；评价报告的证据包按「档案号 + 版本」锁定正式依据。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def archive_no_for(entry: dict[str, Any]) -> str:
    """返回记录档案号；没有则按 id 生成并写回，保证同一记录始终一致。"""
    number = entry.get("档案号")
    if not number:
        year = datetime.now().year
        number = f"PS-{year}-{int(entry.get('id', 0)):04d}"
        entry["档案号"] = number
    return str(number)


def normalize_source(entry: dict[str, Any]) -> dict[str, Any]:
    """补齐档案号与版本字段，返回同一条记录（就地修改）。"""
    archive_no_for(entry)
    entry.setdefault("版本", 1)
    entry.setdefault("更正次数", 0)
    return entry


class PollutionSourceService(BaseModuleService):
    MODULE = "pollution_source"
    ENTITY = "排查记录"
    OPERATION_TERM = "开始排查"
    LIST_FIELDS = ["排查区域", "污染类型", "疑似来源", "污染程度", "排查人员", "排查日期", "排查状态", "备注说明"]
    REQUIRED_FIELDS = ["排查区域", "污染类型", "疑似来源"]
    STATUS_ORDER = ["待排查", "排查中", "已提交", "已确认"]
    ACTION_RULES = {"开始排查": "排查中", "提交结果": "已提交", "确认来源": "已确认"}
    NEGATIVE_ACTIONS = []

    # 允许通过更正接口修改的字段（排查状态走动作流转，不在这里改）
    CORRECTABLE_FIELDS = ["排查区域", "污染类型", "疑似来源", "污染程度", "排查人员", "排查日期", "备注说明"]

    def list_entries(self, **kwargs):
        # 先补齐档案号/版本，避免旧数据在列表里缺列
        for row in store.rows(self.MODULE):
            normalize_source(row)
        return super().list_entries(**kwargs)

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is not None:
            normalize_source(entry)
        return entry

    def create_entry(self, values: dict[str, Any]):
        entry, missing = super().create_entry(values)
        if entry is not None:
            normalize_source(entry)
        return entry, missing

    def correct(self, entry_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """登记一条迟到更正：更新字段、版本号 +1，档案号保持不变。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        normalize_source(entry)

        changes: dict[str, Any] = {}
        for field in self.CORRECTABLE_FIELDS:
            if field not in values:
                continue
            new_value = values.get(field)
            if new_value is None:
                continue
            new_value = str(new_value).strip()
            if new_value != str(entry.get(field) or ""):
                changes[field] = new_value

        if not changes:
            return entry, "没有检测到需要更正的字段"

        previous = int(entry.get("版本", 1))
        entry.update(changes)
        entry["版本"] = previous + 1
        entry["更正次数"] = int(entry.get("更正次数", 0)) + 1
        entry["最近更正"] = _now()
        entry["最近更正字段"] = "、".join(changes)
        entry["pending"] = entry.get("status") != self.STATUS_ORDER[-1]
        return entry, f"排查来源档案 {entry['档案号']} 已更正至 v{entry['版本']}"
