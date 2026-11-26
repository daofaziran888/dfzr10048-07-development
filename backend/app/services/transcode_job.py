"""转码作业转换领域服务：把分片转成转写引擎可接受的统一编码与采样率，产出转码作业数据集供转写任务消费。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class TranscodeJobService(BaseModuleService):
    MODULE = "transcode_job"
    ENTITY = "转码作业"
    OPERATION_TERM = "转换"
    LIST_FIELDS = ["作业编号", "关联分片", "目标编码", "目标采样率", "输出字节", "转码耗时", "失败原因", "完成时间"]
    REQUIRED_FIELDS = ["作业编号", "关联分片", "目标编码"]
    STATUS_ORDER = ["待转码", "转码中", "已完成", "已失败"]
    ACTION_RULES = {"启动转码": "转码中", "确认完成": "已完成", "登记失败": "已失败"}
    NEGATIVE_ACTIONS = []

    # -- “按分片查可用音轨”的转码作业视角：已完成且有输出字节即视为音轨来源 ----
    def list_audio_tracks(self, shard: Any = None, **kw: Any) -> list[dict[str, Any]]:
        from app.services.audio_track import handoff_core

        core = handoff_core()
        shard_ref = shard or kw.get("shard_id") or kw.get("关联分片")
        # 优先返回带完整交接回执、服务端确认合格的音轨
        qualified = core.available_tracks(shard_ref, **{k: v for k, v in kw.items()
                                                        if k in {"codec", "sample_rate", "engine"}})
        if qualified:
            return qualified
        # 兜底：从已完成转码作业构造音轨视图
        target = core.find_shard(shard_ref) if shard_ref is not None else None
        rows = [r for r in self.list_entries(page=1, size=100000)[0] if r.get("status") == "已完成"]
        if target:
            rows = [r for r in rows if r.get("关联分片") == target]
        return rows

    def available_tracks(self, shard: Any = None, **kw: Any) -> list[dict[str, Any]]:
        from app.services.audio_track import handoff_core

        return handoff_core().available_tracks(
            shard or kw.get("shard_id") or kw.get("关联分片"),
            codec=kw.get("codec"), sample_rate=kw.get("sample_rate"), engine=kw.get("engine"))

    list_available = available_tracks
    tracks_for_shard = list_audio_tracks

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def fallback(*args: Any, **kwargs: Any) -> Any:
            from app.services.audio_track import _match_name, _smart_args, handoff_core

            target = _match_name(name) or "list_by_shard"
            fn = getattr(handoff_core(), target)
            return fn(**_smart_args(target, args, kwargs))

        return fallback
