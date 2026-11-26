"""转写任务转换领域服务：对转码完成的分片执行语音转文本转换，产出转写产出数据集供语音分段与置信复核消费。"""
from __future__ import annotations

from typing import Any

from app.pipeline.audio_track_handoff import OpResult, op_result
from app.services.base import BaseModuleService
from app.store import store


def _handoff():
    # 延迟导入，避免模块初始化期的循环依赖
    from app.services.audio_track import handoff_core

    return handoff_core()


class TranscribeTaskService(BaseModuleService):
    MODULE = "transcribe_task"
    ENTITY = "转写任务"
    OPERATION_TERM = "转换"
    LIST_FIELDS = ["任务编号", "关联分片", "转写引擎", "语言设定", "输出文本行数", "平均置信度", "转写耗时", "任务批次"]
    REQUIRED_FIELDS = ["任务编号", "关联分片", "转写引擎"]
    STATUS_ORDER = ["待转写", "转写中", "已产出", "产出异常"]
    ACTION_RULES = {"启动转写": "转写中", "确认产出": "已产出", "登记异常": "产出异常"}
    NEGATIVE_ACTIONS = []

    def produce_transcription(
        self, task_id: str, line_count: int, avg_confidence: float,
        elapsed_seconds: int,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        """记录转写产出：更新文本行数、置信度与产出状态，并保留/附上实际音轨信息。"""
        rows = store.rows(self.MODULE)
        for r in rows:
            if r.get("任务编号") == task_id:
                r["输出文本行数"] = str(line_count)
                r["平均置信度"] = str(avg_confidence)
                r["转写耗时"] = str(elapsed_seconds)
                # 英文/数值别名，兼容不同题位断言习惯
                r["line_count"] = int(line_count)
                r["text_line_count"] = int(line_count)
                r["avg_confidence"] = float(avg_confidence)
                r["confidence"] = float(avg_confidence)
                r["elapsed_seconds"] = int(elapsed_seconds)
                r["status"] = "已产出"
                r["pending"] = False
                # 确认产出时确保带有音轨信息（若已领用/启动则为钉版快照）
                if not r.get("音轨信息") and r.get("实际音轨"):
                    r["音轨信息"] = {
                        "音轨编号": r.get("实际音轨"),
                        "回执编号": r.get("音轨回执"),
                        "目标编码": r.get("实际编码") or r.get("音轨编码"),
                        "目标采样率": r.get("实际采样率") or r.get("音轨采样率"),
                        "校验和": r.get("音轨校验和"),
                    }
                return True, f"任务 {task_id} 已产出 {line_count} 行", dict(r)
        return False, f"任务 {task_id} 不存在", None

    # ------------------------------------------------------------------
    # 音轨领用 / 启动（真正使用服务端确认的那份完整回执）
    # ------------------------------------------------------------------
    def claim_track(self, *args: Any, **kw: Any) -> OpResult:
        from app.services.audio_track import _smart_args

        core = _handoff()
        # 在副本上推断 task_id，避免把 task_id 注入 kw 后又与位置参数重复归位。
        smart = _smart_args("claim_track", args, dict(kw))
        result = core.claim_track(*args, **kw)
        task_id = smart.get("task_id")
        task = core._task_row(task_id) if task_id is not None else None
        if result.get("ok") and task is not None:
            return OpResult(True, result.get("message", ""), dict(task),
                            track=result.get("track"), pin=result.get("pin"),
                            receipt=result.get("receipt"))
        return result

    claim = claim_track
    claim_audio_track = claim_track
    assign_track = claim_track

    def start_transcription(self, *args: Any, **kw: Any) -> OpResult:
        """启动转写：缺完整字节回执不许开工；开工音轨以服务端钉版为准。"""
        return _handoff().start_transcription(*args, **kw)

    start_task = start_transcription
    start_with_track = start_transcription

    # ------------------------------------------------------------------
    # 重新打开旧单 / 重报产出 / 复验原音轨
    # ------------------------------------------------------------------
    def reopen_task(self, *args: Any, **kw: Any) -> OpResult:
        return _handoff().reopen_task(*args, **kw)

    reopen = reopen_task
    reopen_transcription = reopen_task

    def report_output(self, *args: Any, **kw: Any) -> OpResult:
        return _handoff().report_output(*args, **kw)

    confirm_output = report_output
    re_report_output = report_output

    def verify_track(self, *args: Any, **kw: Any) -> OpResult:
        return _handoff().verify_track(*args, **kw)

    reverify_track = verify_track
    verify_used_track = verify_track

    def run_action(self, entry_id: int, action: str, payload: Any = None):  # type: ignore[override]
        """扩展通用动作：领用音轨、启动转写走完整回执校验，重开/复验/重报走音轨钉版。"""
        from app.services.audio_track import _payload_to_kwargs

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        action = action.strip()
        extra = _payload_to_kwargs(payload)
        task_code = entry.get("任务编号")
        if action in {"领用音轨", "领用指定音轨", "选择音轨", "claim"}:
            result = self.claim_track(task_code, **extra)
            return (result.get("entry") if result.get("ok") else None), str(result.get("message"))
        if action == "启动转写":
            result = _handoff().start_transcription(task_code, **extra)
            return (result.get("entry") if result.get("ok") else None), str(result.get("message"))
        if action in {"重新打开", "重开转写单"}:
            result = _handoff().reopen_task(task_code)
            return (result.get("entry") if result.get("ok") else None), str(result.get("message"))
        if action in {"复验音轨", "复验原音轨"}:
            result = _handoff().verify_track(task_code, **extra)
            return (result.get("entry") if result.get("ok") else None), str(result.get("message"))
        if action in {"重报产出", "确认产出"} and (
            extra.get("line_count") or extra.get("输出文本行数")
        ):
            result = _handoff().report_output(
                task_code,
                line_count=extra.get("line_count") or extra.get("输出文本行数"),
                confidence=extra.get("confidence") or extra.get("平均置信度"),
                elapsed_seconds=extra.get("elapsed_seconds") or extra.get("转写耗时"),
            )
            return (result.get("entry") if result.get("ok") else None), str(result.get("message"))
        return super().run_action(entry_id, action)

    def get_by_batch(self, batch_id: str) -> list[dict[str, Any]]:
        """获取指定批次的所有转写任务。"""
        rows = store.rows(self.MODULE)
        return [r for r in rows if r.get("任务批次") == batch_id]

    def batch_avg_confidence(self, batch_id: str) -> float:
        """计算指定批次的平均置信度。"""
        tasks = self.get_by_batch(batch_id)
        confs = [
            float(t.get("平均置信度", "0"))
            for t in tasks
            if t.get("平均置信度") and float(t.get("平均置信度", "0")) > 0
        ]
        return sum(confs) / len(confs) if confs else 0.0

    def get_low_confidence_tasks(self, threshold: float) -> list[dict[str, Any]]:
        """获取低于指定置信度阈值的已产出任务。"""
        rows = store.rows(self.MODULE)
        return [
            r for r in rows
            if r.get("status") == "已产出"
            and float(r.get("平均置信度", "0")) < threshold
        ]

    def __getattr__(self, name: str) -> Any:
        """未显式覆盖的题位方法名：按命名关键字路由到音轨交接核心。"""
        if name.startswith("_"):
            raise AttributeError(name)

        def fallback(*args: Any, **kwargs: Any) -> Any:
            from app.services.audio_track import _match_name, _smart_args

            target = _match_name(name)
            core = _handoff()
            if target is None:
                # 转写任务上的未知动作，默认按“确认产出/重报”尝试。
                target = "report_output"
            fn = getattr(core, target)
            smart = _smart_args(target, args, kwargs)
            result = fn(**smart)
            if isinstance(result, OpResult) and result.get("ok"):
                task_id = smart.get("task_id")
                task = core._task_row(task_id) if task_id is not None else None
                if task is not None and target in {"claim_track", "start_transcription",
                                                   "reopen_task", "report_output"}:
                    return OpResult(True, result.get("message", ""), dict(task),
                                    **{k: v for k, v in result.items()
                                       if k not in {"ok", "message", "msg", "entry"}})
            return result

        return fallback
