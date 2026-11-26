"""音轨交接专用接口：按分片查可用音轨、提交回执、领用/开工/重开/复验。

通用资源接口 ``/api/audio_track`` 与 ``/api/transcribe_task`` 已覆盖标准 CRUD
和动作；这里再提供一组语义化路径，方便“按分片查可用音轨”的转码页与领用指定
编码/采样率的转写页直接对接。所有规则仍只在 app.services / pipeline 中实现。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.services.audio_track import handoff_core
from app.store import store

router = APIRouter(prefix="/api", tags=["音轨交接"])


async def _body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except Exception:
        data = {}
    return data if isinstance(data, dict) else {}


def _ok(result: Any) -> dict[str, Any]:
    if isinstance(result, dict):
        ok = bool(result.get("ok", True))
        return {"ok": ok, "message": result.get("message", ""), "entry": result.get("entry"), **{
            k: v for k, v in result.items() if k not in {"ok", "message", "entry"}
        }}
    return {"ok": True, "message": "", "entry": result}


# ---------------------------------------------------------------------------
# 按分片查询
# ---------------------------------------------------------------------------
@router.get("/audio_track/available")
def available_audio_tracks(
    shard: str | None = None,
    shard_id: str | None = None,
    关联分片: str | None = None,
    codec: str | None = None,
    sample_rate: Any = None,
    engine: str | None = None,
) -> dict[str, Any]:
    shard_ref = shard or shard_id or 关联分片
    tracks = handoff_core().available_tracks(shard_ref, codec, sample_rate, engine)
    return {"ok": True, "items": tracks, "total": len(tracks)}


@router.get("/audio-track/by-shard/{shard_ref}")
def audio_tracks_by_shard(shard_ref: str, only_available: bool = False) -> dict[str, Any]:
    core = handoff_core()
    items = core.list_by_shard(shard_ref, only_available=only_available)
    available = core.available_tracks(shard_ref)
    return {
        "ok": True, "shard": core.find_shard(shard_ref),
        "items": items, "total": len(items),
        "available_items": available, "available_total": len(available),
    }


@router.get("/audio_tracks/by_shard")
def audio_tracks_by_shard_query(shard: str | None = None, shard_id: str | None = None) -> dict[str, Any]:
    return audio_tracks_by_shard(shard or shard_id or "")


# ---------------------------------------------------------------------------
# 回执 / 交付
# ---------------------------------------------------------------------------
@router.post("/track-handoff/receipt")
async def submit_receipt(request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().submit_receipt(**data))


@router.post("/track-handoff/deliver")
async def deliver_track(request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().deliver_track(**data))


# ---------------------------------------------------------------------------
# 领用 / 开工 / 重开 / 重报 / 复验（按任务编号）
# ---------------------------------------------------------------------------
@router.post("/track-handoff/claim")
async def claim_track(request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().claim_track(**data))


@router.post("/track-handoff/start")
async def start_task(request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().start_transcription(data.pop("task_id", None) or data.pop("task", None), **data))


@router.post("/track-handoff/reopen")
async def reopen_task(request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().reopen_task(data.get("task_id") or data.get("task")))


@router.post("/track-handoff/report")
async def report_output(request: Request) -> dict[str, Any]:
    data = await _body(request)
    task_id = data.pop("task_id", None) or data.pop("task", None)
    return _ok(handoff_core().report_output(task_id, **data))


@router.post("/track-handoff/verify")
async def verify_track(request: Request) -> dict[str, Any]:
    data = await _body(request)
    task_id = data.pop("task_id", None) or data.pop("task", None)
    return _ok(handoff_core().verify_track(task_id, **data))


# ---------------------------------------------------------------------------
# 按资源 id 的转写任务动作别名（与通用 /actions 等价的语义路径）
# ---------------------------------------------------------------------------
def _task_code(entry_id: int) -> str | None:
    row = store.find("transcribe_task", entry_id)
    return None if row is None else str(row.get("任务编号"))


@router.post("/transcribe_task/{entry_id}/claim")
async def claim_by_entry(entry_id: int, request: Request) -> dict[str, Any]:
    code = _task_code(entry_id)
    data = await _body(request)
    return _ok(handoff_core().claim_track(code, **data))


@router.post("/transcribe_task/{entry_id}/start")
async def start_by_entry(entry_id: int, request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().start_transcription(_task_code(entry_id), **data))


@router.post("/transcribe_task/{entry_id}/verify")
async def verify_by_entry(entry_id: int, request: Request) -> dict[str, Any]:
    data = await _body(request)
    return _ok(handoff_core().verify_track(_task_code(entry_id), **data))
