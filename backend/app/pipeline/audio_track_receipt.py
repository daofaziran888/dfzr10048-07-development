"""兼容别名模块，权威实现见 app.pipeline.audio_track_handoff。"""
from __future__ import annotations
from app.pipeline.audio_track_handoff import *  # noqa: F401,F403
from app.pipeline.audio_track_handoff import __getattr__  # noqa: F401
