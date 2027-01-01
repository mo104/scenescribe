import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from django.core.exceptions import ValidationError

# Extension -> MIME type sent to Gemini.
VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/mov",
    ".webm": "video/webm",
    ".avi": "video/avi",
    ".wmv": "video/wmv",
    ".flv": "video/x-flv",
    ".mpg": "video/mpg",
    ".mpeg": "video/mpeg",
    ".3gp": "video/3gpp",
}
ACCEPT_ATTRIBUTE = ",".join(VIDEO_TYPES)
UNSUPPORTED_ERROR = "Unsupported video format. Use MP4, MOV, WebM, AVI, WMV, FLV, MPEG or 3GP."
CONTAINER_BOXES = frozenset({b"moov", b"trak", b"mdia"})
MAX_BOX_DEPTH = 4


@dataclass(frozen=True)
class VideoInfo:
    original_name: str
    size_bytes: int
    duration_seconds: float | None


def has_video_signature(extension: str, header: bytes) -> bool:
    if extension in (".mp4", ".m4v", ".3gp"):
        return header[4:8] == b"ftyp"
    if extension == ".mov":
        return header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if extension == ".webm":
        return header.startswith(b"\x1a\x45\xdf\xa3")
    if extension == ".avi":
        return header.startswith(b"RIFF") and header[8:12] == b"AVI "
    if extension == ".wmv":
        return header.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11")
    if extension == ".flv":
        return header.startswith(b"FLV")
    return header.startswith((b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3"))


def validate_video_file(uploaded_file, max_bytes: int) -> VideoInfo:
    original_name = Path(uploaded_file.name).name
    size_bytes = uploaded_file.size
    extension = Path(original_name).suffix.lower()

    # The browser's declared MIME type varies between systems, so it is not
    # checked; the extension and the file signature are.
    if extension not in VIDEO_TYPES:
        raise ValidationError(UNSUPPORTED_ERROR)

    if size_bytes <= 0:
        raise ValidationError("The selected file is empty.")

    if size_bytes > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise ValidationError(f"The file is too large. The maximum size is {limit_mb} MB.")

    header = uploaded_file.read(64)
    uploaded_file.seek(0)
    if len(header) < 12 or not has_video_signature(extension, header):
        raise ValidationError(
            f"The file content does not match a {extension[1:].upper()} video. It may be damaged."
        )

    duration_seconds = read_mp4_duration(uploaded_file)
    uploaded_file.seek(0)
    return VideoInfo(
        original_name=original_name,
        size_bytes=size_bytes,
        duration_seconds=duration_seconds,
    )


def validate_stored_video(path: Path, max_bytes: int) -> float | None:
    invalid = ValidationError("The uploaded video is no longer valid. Upload it again.")
    extension = path.suffix.lower()
    if extension not in VIDEO_TYPES or not path.is_file():
        raise invalid
    size_bytes = path.stat().st_size
    if size_bytes <= 0 or size_bytes > max_bytes:
        raise invalid
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) < 12 or not has_video_signature(extension, header):
            raise invalid
        return read_mp4_duration(stream)


def read_mp4_duration(stream) -> float | None:
    stream.seek(0, 2)
    file_size = stream.tell()
    moov_range = None
    mvhd_duration = None
    mdhd_duration = None

    for box_type, payload_start, payload_end in iter_mp4_boxes(stream, 0, file_size):
        if box_type == b"moov":
            moov_range = (payload_start, payload_end)
            break

    if moov_range is None:
        return None

    for box_type, payload_start, payload_end in iter_mp4_boxes(stream, *moov_range, depth=1):
        if box_type == b"mvhd":
            mvhd_duration = parse_movie_header_duration(stream, payload_start, payload_end)
            if mvhd_duration is not None:
                return mvhd_duration
        if box_type == b"trak":
            for inner_type, inner_start, inner_end in iter_mp4_boxes(
                stream, payload_start, payload_end, depth=2
            ):
                if inner_type != b"mdia":
                    continue
                for media_type, media_start, media_end in iter_mp4_boxes(
                    stream, inner_start, inner_end, depth=3
                ):
                    if media_type == b"mdhd":
                        candidate = parse_movie_header_duration(stream, media_start, media_end)
                        if candidate is not None and candidate > 0:
                            mdhd_duration = candidate
                            break

    return mdhd_duration


def iter_mp4_boxes(stream, start: int, end: int, depth: int = 0):
    if depth > MAX_BOX_DEPTH:
        return
    stream.seek(start)
    position = start
    while position + 8 <= end:
        stream.seek(position)
        header = stream.read(8)
        if len(header) < 8:
            break
        size = int.from_bytes(header[0:4], "big")
        box_type = header[4:8]
        header_size = 8
        if size == 1:
            extended = stream.read(8)
            if len(extended) < 8:
                break
            size = int.from_bytes(extended, "big")
            header_size = 16
        elif size == 0:
            size = end - position
        if size < header_size or position + size > end:
            break
        payload_start = position + header_size
        payload_end = position + size
        yield box_type, payload_start, payload_end
        position = payload_end


def parse_movie_header_duration(stream, start: int, end: int) -> float | None:
    if end - start < 20:
        return None
    stream.seek(start)
    data = stream.read(min(end - start, 32))
    version = data[0]
    if version == 0:
        timescale = int.from_bytes(data[12:16], "big")
        duration = int.from_bytes(data[16:20], "big")
    elif version == 1 and len(data) >= 28:
        timescale = int.from_bytes(data[20:24], "big")
        duration = int.from_bytes(data[24:28], "big")
    else:
        return None
    if timescale <= 0 or duration <= 0:
        return None
    return duration / timescale


def generate_stored_filename(extension: str) -> str:
    return f"{uuid.uuid4().hex}{extension.lower()}"


def safe_download_stem(original_name: str) -> str:
    stem = Path(original_name).stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip(".-_")
    cleaned = cleaned[:80].strip(".-_")
    return cleaned or "transcript"
