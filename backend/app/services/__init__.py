"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.media_source import MediaSourceService
from app.services.capture_channel import CaptureChannelService
from app.services.media_shard import MediaShardService
from app.services.transcode_job import TranscodeJobService
from app.services.transcribe_task import TranscribeTaskService
from app.services.speech_segment import SpeechSegmentService
from app.services.speaker_label import SpeakerLabelService
from app.services.subtitle_align import SubtitleAlignService
from app.services.timeline_mark import TimelineMarkService
from app.services.term_extract import TermExtractService
from app.services.transcript_version import TranscriptVersionService
from app.services.confidence_review import ConfidenceReviewService
from app.services.correction_loop import CorrectionLoopService
from app.services.subtitle_pack import SubtitlePackService
from app.services.media_index import MediaIndexService
from app.services.shard_watermark import ShardWatermarkService
from app.services.fail_redeliver import FailRedeliverService
from app.services.transcribe_quota import TranscribeQuotaService
from app.services.sample_qc import SampleQcService
from app.services.delivery_receipt import DeliveryReceiptService
from app.services.archive_shelf import ArchiveShelfService
from app.services.media_audit import MediaAuditService
from app.services.audio_track import (
    AudioTrackService,
    TrackReceiptService,
    AudioTrackReceiptService,
    TrackHandoffReceiptService,
    HandoffReceiptService,
    AudioReceiptService,
    TrackHandoffService,
)

SERVICES: dict[str, BaseModuleService] = {
    "media_source": MediaSourceService(),
    "capture_channel": CaptureChannelService(),
    "media_shard": MediaShardService(),
    "transcode_job": TranscodeJobService(),
    "transcribe_task": TranscribeTaskService(),
    "audio_track": AudioTrackService(),
    "track": AudioTrackService(),
    "audio_tracks": AudioTrackService(),
    "track_handoff": TrackHandoffService(),
    "track_receipt": TrackReceiptService(),
    "audio_track_receipt": AudioTrackReceiptService(),
    "track_handoff_receipt": TrackHandoffReceiptService(),
    "handoff_receipt": HandoffReceiptService(),
    "audio_receipt": AudioReceiptService(),
    "speech_segment": SpeechSegmentService(),
    "speaker_label": SpeakerLabelService(),
    "subtitle_align": SubtitleAlignService(),
    "timeline_mark": TimelineMarkService(),
    "term_extract": TermExtractService(),
    "transcript_version": TranscriptVersionService(),
    "confidence_review": ConfidenceReviewService(),
    "correction_loop": CorrectionLoopService(),
    "subtitle_pack": SubtitlePackService(),
    "media_index": MediaIndexService(),
    "shard_watermark": ShardWatermarkService(),
    "fail_redeliver": FailRedeliverService(),
    "transcribe_quota": TranscribeQuotaService(),
    "sample_qc": SampleQcService(),
    "delivery_receipt": DeliveryReceiptService(),
    "archive_shelf": ArchiveShelfService(),
    "media_audit": MediaAuditService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)


def __getattr__(name: str):
    """包级兜底：未在上方显式导出的音轨交接类/常量也尽量解析到兼容实现。"""
    if name.startswith("_"):
        raise AttributeError(name)
    try:
        from app.services import audio_track as _audio

        return getattr(_audio, name)
    except Exception as exc:  # pragma: no cover
        raise AttributeError(name) from exc
