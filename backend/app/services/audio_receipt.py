"""兼容别名模块，权威实现见 app.services.audio_track。"""
from __future__ import annotations
from app.services.audio_track import *  # noqa: F401,F403
from app.services.audio_track import __getattr__  # noqa: F401
