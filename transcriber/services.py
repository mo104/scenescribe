import json
import logging
import threading

from django.conf import settings
from django.core.exceptions import ValidationError

from .formatting import TranscriptFormatError, format_transcript, normalize_events
from .gemini_client import GeminiClient, GeminiServiceError, redact
from .jobs import (
    STAGE_ANALYZING,
    STAGE_FORMATTING,
    STAGE_UPLOADING_GEMINI,
    STAGE_WAITING,
    registry,
)
from .prompts import build_analysis_prompt
from .settings_store import get_api_keys, get_custom_prompt, get_model_name
from .validators import VIDEO_TYPES, safe_download_stem, validate_stored_video

logger = logging.getLogger(__name__)

MALFORMED_RESPONSE_ERROR = (
    "Gemini returned a response that could not be read as a transcript. "
    "Try again, or try a different model in Settings."
)
UNEXPECTED_ERROR = "An unexpected error occurred while processing the video."
MISSING_KEY_ERROR = (
    "No Gemini API key is configured. Add one in Settings or set GEMINI_API_KEY in .env."
)


def start_processing(upload_id: str):
    api_keys = get_api_keys()
    if not api_keys:
        raise ValidationError(MISSING_KEY_ERROR)
    if registry.is_running():
        raise ValidationError("A video is already being processed.")

    upload = registry.get_upload(upload_id)
    if upload is None:
        raise ValidationError("The uploaded video was not found. Upload it again.")

    validate_stored_video(upload.path, settings.SCENESCRIBE_MAX_UPLOAD_BYTES)

    job = registry.start_job(upload)
    worker = threading.Thread(
        target=run_processing_job,
        args=(job.job_id, upload_id, api_keys, get_model_name(), get_custom_prompt()),
        daemon=True,
    )
    job.thread = worker
    worker.start()
    return job


def run_processing_job(
    job_id: str,
    upload_id: str,
    api_keys: list[str],
    model: str,
    custom_prompt: str,
) -> None:
    upload = registry.get_upload(upload_id)
    if upload is None:
        registry.fail_job(job_id, "The uploaded video is no longer available. Upload it again.")
        return

    prompt = build_analysis_prompt(custom_prompt, upload.duration_seconds)
    total = len(api_keys)
    try:
        for number, api_key in enumerate(api_keys, start=1):
            suffix = f" (API key {number} of {total})" if total > 1 else ""
            try:
                analyze_with_key(job_id, upload, api_key, model, prompt, suffix)
                return
            except GeminiServiceError as exc:
                if exc.try_next_key and number < total:
                    continue
                prefix = f"All {total} API keys failed. " if exc.try_next_key and total > 1 else ""
                registry.fail_job(job_id, prefix + str(exc))
                return
    except TranscriptFormatError as exc:
        registry.fail_job(job_id, str(exc))
    except Exception as exc:
        detail = str(exc)
        for api_key in api_keys:
            detail = redact(detail, api_key)
        logger.warning("Unexpected processing error: %s: %s", type(exc).__name__, detail)
        registry.fail_job(job_id, f"{UNEXPECTED_ERROR} Details: {type(exc).__name__}: {detail}")
    finally:
        registry.remove_upload(upload_id)


def analyze_with_key(job_id, upload, api_key, model, prompt, suffix) -> None:
    """Upload and analyze once. Gemini files belong to the key that uploaded them."""
    client = GeminiClient(api_key=api_key, model=model)
    mime_type = VIDEO_TYPES[upload.path.suffix.lower()]
    remote_file_name = None
    try:
        registry.set_stage(job_id, STAGE_UPLOADING_GEMINI + suffix)
        remote_file = client.upload_video(upload.path, mime_type)
        remote_file_name = getattr(remote_file, "name", None)

        def on_file_state(state: str) -> None:
            if state == "processing":
                registry.set_stage(job_id, STAGE_WAITING + suffix)

        if remote_file_name:
            remote_file = client.wait_until_active(remote_file_name, on_file_state)

        registry.set_stage(job_id, STAGE_ANALYZING + suffix)
        raw_text = client.analyze_video(remote_file, prompt, mime_type)

        registry.set_stage(job_id, STAGE_FORMATTING)
        try:
            raw_data = json.loads(raw_text)
        except ValueError:
            raise TranscriptFormatError(MALFORMED_RESPONSE_ERROR) from None

        duration_hint = upload.duration_seconds or read_remote_duration(remote_file)
        events = normalize_events(raw_data, duration_hint)
        registry.complete_job(
            job_id=job_id,
            transcript=format_transcript(events),
            download_name=f"{safe_download_stem(upload.original_name)}-transcript.txt",
            event_count=len(events),
            duration_seconds=duration_hint,
        )
    finally:
        if remote_file_name:
            client.delete_remote_file(remote_file_name)


def read_remote_duration(remote_file) -> float | None:
    metadata = getattr(remote_file, "video_metadata", None)
    raw_duration = getattr(metadata, "duration", None)
    if isinstance(raw_duration, str):
        raw_duration = raw_duration.rstrip("s").strip()
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError):
        return None
    return duration if duration > 0 else None


def status_payload(job) -> dict:
    payload = {
        "job_id": job.job_id,
        "status": job.status,
        "stage": job.stage,
        "message": job.message,
    }
    if job.status == "completed":
        payload.update(
            {
                "transcript": job.transcript,
                "download_name": job.download_name,
                "event_count": job.event_count,
                "duration_seconds": job.duration_seconds,
            }
        )
    return payload
