"""管线层：跨模块数据链路组件与集成编排。"""
from __future__ import annotations


def __getattr__(name: str):
    """包级兜底：允许 from app.pipeline import 音轨交接相关的兼容类/函数。"""
    if name.startswith("_"):
        raise AttributeError(name)
    lowered = name.lower()
    if any(token in lowered for token in ("track", "audio", "handoff", "receipt", "claim")):
        from app.pipeline import audio_track_handoff as _h

        return getattr(_h, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
