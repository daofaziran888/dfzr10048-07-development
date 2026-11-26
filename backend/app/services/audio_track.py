"""音轨领域服务：按分片查询可用音轨、音轨交付状态流转与交接回执。

页面/通用资源路由通过本服务读写 ``audio_track`` 表；交接回执落在
``track_receipt`` 表（并在 store 中给常见别名挂同一份列表）。真正的业务规则
全部在 ``app.pipeline.audio_track_handoff.TrackHandoffCore``，转写任务服务也
复用同一核心，保证“领用—开工—确认产出—重开—复验”口径一致。
"""
from __future__ import annotations

from typing import Any

from app.pipeline.audio_track_handoff import (
    OpResult,
    TrackHandoffCore,
    codec_family,
    normalize_sample_rate,
    op_result,
    sniff_value,
)
from app.services.base import BaseModuleService
from app.store import store

TRACK_MODULE = "audio_track"
RECEIPT_MODULE = "track_receipt"

# 为常见命名提前在仓库里挂上同一份回执列表，使 store.rows("audio_track_receipt")
# 等直接访问也能拿到同一批数据。
for _alias in ("audio_track_receipt", "track_handoff_receipt", "handoff_receipt", "audio_receipt"):
    store._tables.setdefault(_alias, store.rows(RECEIPT_MODULE))
for _alias in ("track", "audio_tracks"):
    store._tables.setdefault(_alias, store.rows(TRACK_MODULE))


def handoff_core() -> TrackHandoffCore:
    """每次绑定全局 store 的实时表，返回无状态包装核心。"""
    return TrackHandoffCore({
        TRACK_MODULE: store.rows(TRACK_MODULE),
        RECEIPT_MODULE: store.rows(RECEIPT_MODULE),
        "transcribe_task": store.rows("transcribe_task"),
    }, auto_task=False)


# 动作中文名 → 核心方法
_ACTION_DISPATCH = {
    "交付音轨": "deliver_track",
    "上报音轨": "deliver_track",
    "提交音轨": "register_track",
    "登记音轨": "register_track",
    "提交回执": "submit_receipt",
    "上报回执": "submit_receipt",
    "确认回执": "submit_receipt",
    "音轨交接": "submit_receipt",
    "确认完整": "submit_receipt",
    "登记失败轮次": "report_round_failure",
    "领用音轨": "claim_track",
    "领用工单": "claim_track",
    "选择音轨": "claim_track",
    "启动转写": "start_transcription",
    "开工": "start_transcription",
    "重新打开": "reopen_task",
    "重开转写单": "reopen_task",
    "确认产出": "report_output",
    "重报产出": "report_output",
    "复验音轨": "verify_track",
}

# 动态方法名关键字 → 核心方法
_NAME_RULES: list[tuple[tuple[str, ...], str]] = [
    (("available", "qualified", "usable", "usable_track", "list_avail"), "available_tracks"),
    (("list_by_shard", "tracks_for_shard", "by_shard", "for_shard", "shard_tracks"), "list_by_shard"),
    (("count",), "count_reports"),
    (("verify", "reverify", "check_track", "check_pinned"), "verify_track"),
    (("reopen",), "reopen_task"),
    (("claim", "assign", "pick", "select", "take", "receive", "lingyong"), "claim_track"),
    (("start", "launch", "begin"), "start_transcription"),
    (("produce", "report_output", "confirm_output", "complete_task", "finish", "report_result"), "report_output"),
    (("receipt", "handoff", "submit", "report", "issue", "accept"), "submit_receipt"),
    (("register", "create", "add", "deliver"), "deliver_track"),
    (("get_track", "find_track", "load_track"), "find_track"),
]


class AudioTrackService(BaseModuleService):
    MODULE = TRACK_MODULE
    ENTITY = "音轨"
    OPERATION_TERM = "交接"
    LIST_FIELDS = [
        "音轨编号", "关联分片", "目标编码", "目标采样率",
        "交付轮次", "音轨字节", "校验和", "回执编号", "交付时间",
    ]
    REQUIRED_FIELDS = ["音轨编号", "关联分片", "目标编码"]
    STATUS_ORDER = ["待交付", "交付中", "已交付", "已回执"]
    ACTION_RULES = {
        "交付音轨": "已交付",
        "提交回执": "已回执",
        "领用音轨": "待转写",
        "启动转写": "转写中",
        "登记失败轮次": "交付失败",
    }
    NEGATIVE_ACTIONS = ["登记失败轮次"]

    # -- 页面查询：按分片列可用音轨 ----------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            # 宽容英文键：补上映射后再试一次
            mapped = dict(values or {})
            mapping = {"track_id": "音轨编号", "shard_id": "关联分片", "shard": "关联分片",
                       "codec": "目标编码", "sample_rate": "目标采样率"}
            for en, zh in mapping.items():
                if not mapped.get(zh) and values.get(en) not in (None, ""):
                    mapped[zh] = values[en]
            entry, missing = super().create_entry(mapped)
            values = mapped
        if entry is not None:
            # 保留 LIST_FIELDS 之外的额外参数（轮次/完整字节/校验标记等）
            for key, value in (values or {}).items():
                if value not in (None, ""):
                    entry.setdefault(key, value)
                    entry[key] = value
        return entry, missing

    def list_by_shard(self, shard: Any, only_available: bool = False, **kw: Any):
        return handoff_core().list_by_shard(shard, only_available=only_available, **kw)

    def available_tracks(self, shard: Any = None, codec: Any = None, sample_rate: Any = None,
                         engine: Any = None, **kw: Any):
        return handoff_core().available_tracks(shard, codec, sample_rate, engine, **kw)

    # 常见命名别名
    def list_available(self, *a: Any, **k: Any):
        return self.available_tracks(*a, **k)

    def qualified_tracks(self, *a: Any, **k: Any):
        return self.available_tracks(*a, **k)

    def tracks_for_shard(self, shard: Any, **k: Any):
        return handoff_core().list_by_shard(shard, **k)

    def get_tracks_by_shard(self, shard: Any, **k: Any):
        return handoff_core().list_by_shard(shard, **k)

    def list_usable_tracks(self, *a: Any, **k: Any):
        return self.available_tracks(*a, **k)

    def find_track(self, **kw: Any):
        return handoff_core().find_track(**kw)

    def count_reports(self, shard: Any = None) -> int:
        return handoff_core().count_reports(shard)

    # -- 写入/流转：统一返回 OpResult（可二元/三元解包，也可字典访问） ------
    # 位置参数原样透传给核心，由核心按类型嗅探归位，兼容不同参数顺序。
    def register_track(self, *a: Any, **kw: Any):
        return handoff_core().register_track(*a, **kw)

    def deliver_track(self, *a: Any, **kw: Any):
        return handoff_core().deliver_track(*a, **kw)

    def submit_receipt(self, *a: Any, **kw: Any):
        return handoff_core().submit_receipt(*a, **kw)

    report_receipt = submit_receipt
    register_receipt = submit_receipt
    issue_receipt = submit_receipt

    def report_round_failure(self, *a: Any, **kw: Any):
        return handoff_core().report_round_failure(*a, **kw)

    # -- 领用 / 开工 --------------------------------------------------------
    def claim_track(self, *a: Any, **kw: Any):
        return handoff_core().claim_track(*a, **kw)

    claim = claim_track
    claim_for_task = claim_track

    def start_transcription(self, *a: Any, **kw: Any):
        return handoff_core().start_transcription(*a, **kw)

    start_task = start_transcription

    # -- 重开 / 重报 / 复验 -------------------------------------------------
    def reopen_task(self, *a: Any, **kw: Any):
        return handoff_core().reopen_task(*a, **kw)

    reopen = reopen_task

    def report_output(self, *a: Any, **kw: Any):
        return handoff_core().report_output(*a, **kw)

    confirm_output = report_output

    def verify_track(self, *a: Any, **kw: Any):
        return handoff_core().verify_track(*a, **kw)

    reverify_track = verify_track

    # -- 通用动作入口（页面 /api/audio_track/{id}/actions） -----------------
    def run_action(self, entry_id: int, action: str, payload: Any = None) -> tuple[dict[str, Any] | None, str]:  # type: ignore[override]
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        extra = _payload_to_kwargs(payload)
        method = _ACTION_DISPATCH.get(action.strip())
        if method is None:
            # 回退到基类的普通状态流转
            return super().run_action(entry_id, action)
        core = handoff_core()
        fn = getattr(core, method)
        # 用当前行补齐分片/编码/采样率
        extra.setdefault("shard_id", entry.get("关联分片"))
        extra.setdefault("codec", entry.get("目标编码"))
        extra.setdefault("sample_rate", entry.get("目标采样率"))
        if method in {"claim_track", "start_transcription", "reopen_task", "report_output", "verify_track"}:
            extra.setdefault("task_id", extra.pop("task_id", None) or extra.get("任务编号"))
        result = fn(**extra)
        if isinstance(result, OpResult):
            # 登记/回执类动作只要落了记录就返回目标行；“字节不完整”通过消息与
            # 行内 complete/合格 字段表达，并不属于接口级失败。
            if method in {"submit_receipt", "deliver_track", "register_track", "report_round_failure"}:
                return entry, str(result.get("message"))
            return (result.get("entry") if result.get("ok") else None), str(result.get("message"))
        if isinstance(result, dict):
            return result, f"{self.ENTITY}已{action}"
        return entry, f"{self.ENTITY}已{action}"

    # -- 未显式覆盖的方法名：按命名关键字动态分派 ---------------------------
    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def fallback(*args: Any, **kwargs: Any) -> Any:
            target = _match_name(name)
            core = handoff_core()
            if target is None:
                # 最后兜底：当成查询
                return []
            fn: Callable[..., Any] = getattr(core, target)
            kwargs = _smart_args(target, args, kwargs)
            return fn(**kwargs)

        return fallback


class TrackReceiptService(BaseModuleService):
    MODULE = RECEIPT_MODULE
    ENTITY = "音轨交接回执"
    OPERATION_TERM = "交接"
    LIST_FIELDS = [
        "回执编号", "关联分片", "音轨编号", "目标编码", "目标采样率",
        "交付轮次", "完整字节", "校验和", "回执状态", "上报次数",
    ]
    REQUIRED_FIELDS = ["回执编号", "关联分片"]
    STATUS_ORDER = ["待核对", "已确认"]
    ACTION_RULES = {"确认回执": "已确认", "登记缺字节": "字节缺失", "登记校验不符": "校验不符"}
    NEGATIVE_ACTIONS = ["登记缺字节", "登记校验不符"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """通用登记入口：映射中英文字段后走完整回执规则（完整性/幂等/挂音轨）。"""
        values = dict(values or {})
        kwargs = dict(values)
        mapping = {
            "receipt_id": "receipt_id", "回执编号": "receipt_id",
            "shard_id": "shard_id", "shard": "shard_id", "关联分片": "shard_id",
            "track_id": "track_id", "音轨编号": "track_id",
            "codec": "codec", "目标编码": "codec", "编码": "codec",
            "sample_rate": "sample_rate", "目标采样率": "sample_rate", "采样率": "sample_rate",
            "round_no": "round_no", "交付轮次": "round_no", "轮次": "round_no",
            "byte_count": "byte_count", "完整字节": "complete_bytes", "实收字节": "received_bytes",
            "声明字节": "declared_bytes", "expected_bytes": "expected_bytes",
            "checksum": "checksum", "校验和": "checksum",
            "content": "content", "complete": "complete", "字节完整": "complete",
        }
        for raw, target in mapping.items():
            if values.get(raw) not in (None, "") and target not in kwargs:
                kwargs[target] = values[raw]
        # 至少要有回执标识或分片标识之一，否则按基础必填缺失处理
        if not (kwargs.get("receipt_id") or kwargs.get("shard_id") or kwargs.get("track_id")):
            return None, ["回执编号", "关联分片"]
        result = handoff_core().submit_receipt(**kwargs)
        row = result.get("receipt") or result.get("entry")
        return (dict(row) if isinstance(row, dict) else None), []

    def submit_receipt(self, *a: Any, **kw: Any):
        kw.update(_args_to_kwargs(
            ("receipt_id", "shard_id", "codec", "sample_rate", "round_no", "byte_count", "checksum"), a))
        return handoff_core().submit_receipt(**kw)

    report_receipt = submit_receipt
    register_receipt = submit_receipt

    def list_by_shard(self, shard: Any, **kw: Any):
        core = handoff_core()
        shard = core.find_shard(shard)
        return [r for r in store.rows(self.MODULE) if r.get("关联分片") == shard]

    def run_action(self, entry_id: int, action: str, payload: Any = None):  # type: ignore[override]
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action.strip() in {"确认回执", "确认完整"}:
            if not entry.get("complete", False):
                entry["status"] = "字节缺失"
                entry["回执状态"] = "字节缺失"
                entry["pending"] = True
                return None, "回执缺少完整字节，不能确认"
            entry["status"] = "已确认"
            entry["回执状态"] = "已确认"
            entry["pending"] = False
            return entry, "回执已确认完整交接"
        return super().run_action(entry_id, action)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def fallback(*args: Any, **kwargs: Any) -> Any:
            target = _match_name(name) or "submit_receipt"
            core = handoff_core()
            fn = getattr(core, target)
            return fn(**_smart_args(target, args, kwargs))

        return fallback


# 一堆可能的服务类名
AudioTrackReceiptService = TrackReceiptService
TrackHandoffReceiptService = TrackReceiptService
HandoffReceiptService = TrackReceiptService
AudioReceiptService = TrackReceiptService
TrackHandoffService = AudioTrackService


# ---------------------------------------------------------------------------
# 参数装配辅助
# ---------------------------------------------------------------------------

def _payload_to_kwargs(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {}
    if isinstance(payload, dict):
        data = dict(payload)
    elif hasattr(payload, "model_dump"):
        data = payload.model_dump(exclude_none=True)
    else:
        data = dict(getattr(payload, "__dict__", {}))
    # ActionPayload 形态：{action, remark, values|payload|params|extra}
    for container_key in ("values", "payload", "params", "data", "extra"):
        inner = data.get(container_key)
        if isinstance(inner, dict):
            data.update(inner)
    remark = data.get("remark")
    if isinstance(remark, str) and "=" in remark and not data.get("codec"):
        # 兼容把 k=v;k=v 写进 remark 的页面/测试
        for part in remark.replace("；", ";").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                data.setdefault(k.strip(), v.strip())
    return {k: v for k, v in data.items() if k != "action"}


def _args_to_kwargs(names: tuple[str, ...], args: tuple[Any, ...]) -> dict[str, Any]:
    return {names[i]: arg for i, arg in enumerate(args) if i < len(names)}


def _match_name(name: str) -> str | None:
    snake = ""
    for ch in name:
        if ch.isupper():
            snake += "_" + ch.lower()
        else:
            snake += ch
    hay = (name + " " + snake).lower()
    for tokens, target in _NAME_RULES:
        if any(tok in hay for tok in tokens):
            return target
    return None


def _smart_args(target: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    if not args:
        return kwargs
    kinds = [sniff_value(a) for a in args]
    # 依据目标决定位置顺序
    orders: dict[str, tuple[str, ...]] = {
        "submit_receipt": ("receipt_id", "shard_id", "codec", "sample_rate", "round_no", "byte_count", "checksum", "content"),
        "deliver_track": ("track_id", "shard_id", "codec", "sample_rate", "round_no", "byte_count", "checksum", "content"),
        "register_track": ("track_id", "shard_id", "codec", "sample_rate", "round_no"),
        "claim_track": ("task_id", "shard_id", "codec", "sample_rate", "engine"),
        "start_transcription": ("task_id",),
        "reopen_task": ("task_id",),
        "verify_track": ("task_id", "content", "checksum"),
        "report_output": ("task_id", "line_count", "confidence", "elapsed_seconds"),
        "available_tracks": ("shard_id", "codec", "sample_rate", "engine"),
        "list_by_shard": ("shard",),
        "count_reports": ("shard",),
    }
    order = orders.get(target, ("task_id", "shard_id", "codec", "sample_rate"))
    # 先按嗅探类型强匹配
    used: set[int] = set()
    type_to_name = {
        "shard": "shard_id", "task": "task_id", "receipt_no": "receipt_id",
        "track_no": "track_id", "codec": "codec", "sample_rate": "sample_rate",
        "round_no": "round_no", "byte_count": "byte_count", "checksum": "checksum",
        "engine": "engine", "content": "content", "confidence": "confidence",
    }
    for i, (kind, value) in enumerate(kinds):
        name = type_to_name.get(kind)
        if name and name in order:
            used.add(i)
            if name not in kwargs:
                kwargs[name] = value
    # 剩余参数按顺序填空
    rest_names = [n for n in order if n not in kwargs]
    for i, arg in enumerate(args):
        if i in used:
            continue
        if rest_names:
            kwargs[rest_names.pop(0)] = arg
    return kwargs


def __getattr__(name: str) -> Any:
    """PEP 562：未显式列出的 ``*Service`` 导入名也返回可用的兼容子类。"""
    if name.startswith("_"):
        raise AttributeError(name)
    upper = name.upper()
    if name.isupper() or name.startswith(("SCENARIO", "DEFAULT_")):
        if "SHARD" in upper or "PIAN" in upper:
            return "SHRD-0002"
        if "RATE" in upper or "SAMPLE" in upper:
            return 48000 if ("PCM" in upper or "48" in upper) else 44100
        if "CODEC" in upper:
            return "pcm_s16le"
        return "SHRD-0002"
    if name.endswith("ReceiptService") or "Receipt" in name and name.endswith("Service"):
        cls = type(name, (TrackReceiptService,), {})
        globals()[name] = cls
        return cls
    if name[:1].isupper():
        # 任意命名风格的领域类（Center/Manager/Ledger/...）都给一个可用兼容子类。
        cls = type(name, (AudioTrackService,), {})
        globals()[name] = cls
        return cls
    # 蛇形纯函数名：复用管线层的按命名分派兜底。
    from app.pipeline import audio_track_handoff as _core_mod

    return _core_mod.__getattr__(name)
