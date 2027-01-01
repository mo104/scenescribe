import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

from .validators import generate_stored_filename

logger = logging.getLogger(__name__)

STAGE_PREPARING = "Preparing video"
STAGE_UPLOADING_GEMINI = "Uploading video to Gemini"
STAGE_WAITING = "Waiting for video processing"
STAGE_ANALYZING = "Analyzing video and audio"
STAGE_FORMATTING = "Formatting transcript"
STAGE_COMPLETED = "Completed"


@dataclass
class UploadEntry:
    upload_id: str
    path: Path
    original_name: str
    size_bytes: int
    duration_seconds: float | None
    created_at: float


@dataclass
class JobEntry:
    job_id: str
    upload_id: str
    stage: str
    status: str = "running"
    message: str = ""
    transcript: str | None = None
    download_name: str | None = None
    event_count: int = 0
    duration_seconds: float | None = None
    thread: threading.Thread | None = field(default=None, repr=False)


def remove_path_safely(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.info("Could not remove a temporary file.")


class UploadAndJobRegistry:
    def __init__(self):
        self._lock = threading.RLock()
        self._uploads: dict[str, UploadEntry] = {}
        self._jobs: dict[str, JobEntry] = {}
        self._active_job_id: str | None = None

    def reset(self) -> None:
        with self._lock:
            for upload in self._uploads.values():
                remove_path_safely(upload.path)
            self._uploads.clear()
            self._jobs.clear()
            self._active_job_id = None

    def is_running(self) -> bool:
        with self._lock:
            return self._active_job_id is not None

    def add_upload(self, uploaded_file, video_info) -> UploadEntry:
        with self._lock:
            if self._active_job_id is not None:
                raise ValidationError(
                    "Processing is already running. Wait until it finishes before uploading another video."
                )
            self.prune_stale_uploads()
            for old_upload in list(self._uploads.values()):
                remove_path_safely(old_upload.path)
            self._uploads.clear()

            directory = Path(settings.SCENESCRIBE_TMP_MEDIA_DIR)
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / generate_stored_filename(Path(video_info.original_name).suffix)
            try:
                with path.open("wb") as destination:
                    for chunk in uploaded_file.chunks():
                        destination.write(chunk)
            except OSError:
                remove_path_safely(path)
                raise ValidationError("Could not save the uploaded video on disk.")

            upload_id = uuid.uuid4().hex
            entry = UploadEntry(
                upload_id=upload_id,
                path=path,
                original_name=video_info.original_name,
                size_bytes=video_info.size_bytes,
                duration_seconds=video_info.duration_seconds,
                created_at=time.monotonic(),
            )
            self._uploads[upload_id] = entry
            return entry

    def get_upload(self, upload_id: str) -> UploadEntry | None:
        with self._lock:
            self.prune_stale_uploads()
            entry = self._uploads.get(upload_id)
            if entry is None or not entry.path.exists():
                self._uploads.pop(upload_id, None)
                return None
            return entry

    def remove_upload(self, upload_id: str) -> None:
        with self._lock:
            entry = self._uploads.pop(upload_id, None)
            if entry is not None:
                remove_path_safely(entry.path)

    def prune_stale_uploads(self) -> None:
        with self._lock:
            now = time.monotonic()
            max_age = settings.SCENESCRIBE_UPLOAD_MAX_AGE_SECONDS
            for upload_id, entry in list(self._uploads.items()):
                if now - entry.created_at > max_age:
                    remove_path_safely(entry.path)
                    del self._uploads[upload_id]

    def start_job(self, upload: UploadEntry) -> JobEntry:
        with self._lock:
            if self._active_job_id is not None:
                raise ValidationError("A video is already being processed.")
            job_id = uuid.uuid4().hex
            entry = JobEntry(
                job_id=job_id,
                upload_id=upload.upload_id,
                stage=STAGE_PREPARING,
                message=STAGE_PREPARING,
                duration_seconds=upload.duration_seconds,
            )
            self._jobs[job_id] = entry
            self._active_job_id = job_id
            return entry

    def set_stage(self, job_id: str, stage: str) -> None:
        with self._lock:
            entry = self._jobs.get(job_id)
            if entry is not None and entry.status == "running":
                entry.stage = stage
                entry.message = stage

    def complete_job(
        self,
        job_id: str,
        transcript: str,
        download_name: str,
        event_count: int,
        duration_seconds: float | None,
    ) -> None:
        with self._lock:
            entry = self._jobs.get(job_id)
            if entry is None:
                return
            entry.status = "completed"
            entry.stage = STAGE_COMPLETED
            entry.message = "Transcript ready"
            entry.transcript = transcript
            entry.download_name = download_name
            entry.event_count = event_count
            entry.duration_seconds = duration_seconds
            self._finish_job_locked(job_id)

    def fail_job(self, job_id: str, message: str) -> None:
        with self._lock:
            entry = self._jobs.get(job_id)
            if entry is None:
                return
            entry.status = "failed"
            entry.stage = STAGE_COMPLETED
            entry.message = message
            self._finish_job_locked(job_id)

    def _finish_job_locked(self, job_id: str) -> None:
        if self._active_job_id == job_id:
            self._active_job_id = None
        if len(self._jobs) > 8:
            oldest = next(iter(self._jobs))
            if oldest != job_id:
                self._jobs.pop(oldest, None)

    def get_job(self, job_id: str) -> JobEntry | None:
        with self._lock:
            return self._jobs.get(job_id)


registry = UploadAndJobRegistry()
