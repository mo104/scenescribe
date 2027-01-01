import logging
import math
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

EVENT_TYPE_RANK = {"visual": 0, "speech": 1}
TIMESTAMP_PATTERN = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})$")
BRACKET_WRAPPER = re.compile(r"^\[(.*)\]$", re.DOTALL)


class TranscriptFormatError(Exception):
    pass


@dataclass(frozen=True)
class TranscriptEvent:
    type: str
    start: int
    text: str
    end: int | None = None


def format_timestamp(seconds: float) -> str:
    total_seconds = int(round(max(0.0, float(seconds))))
    minutes, remaining_seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{remaining_seconds:02d}"


def parse_timestamp(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) and number >= 0 else None
    if isinstance(value, str):
        text = value.strip()
        match = TIMESTAMP_PATTERN.fullmatch(text)
        if match:
            hours, minutes, seconds = match.groups()
            total = int(seconds) + 60 * int(minutes)
            if hours is not None:
                total += 3600 * int(hours)
            return float(total)
        try:
            number = float(text)
        except ValueError:
            return None
        return number if math.isfinite(number) and number >= 0 else None
    return None


def normalize_events(raw_response: object, max_duration_seconds: float | None = None) -> list[TranscriptEvent]:
    if isinstance(raw_response, dict):
        raw_events = raw_response.get("events")
    elif isinstance(raw_response, list):
        raw_events = raw_response
    else:
        raise TranscriptFormatError("The analysis response was not in the expected format.")

    if not isinstance(raw_events, list):
        raise TranscriptFormatError("The analysis response did not contain an events list.")

    normalized: list[tuple[int, int, int, TranscriptEvent]] = []
    skipped = 0

    for index, item in enumerate(raw_events):
        event = normalize_event(item, max_duration_seconds)
        if event is None:
            skipped += 1
            continue
        normalized.append((event.start, EVENT_TYPE_RANK[event.type], index, event))

    if skipped:
        logger.info("Skipped %s unusable transcript events.", skipped)

    if not normalized:
        raise TranscriptFormatError("The analysis response contained no usable transcript events.")

    normalized.sort(key=lambda entry: entry[:3])
    return [entry[3] for entry in normalized]


def normalize_event(item: object, max_duration_seconds: float | None) -> TranscriptEvent | None:
    if not isinstance(item, dict):
        return None
    event_type = item.get("type")
    if not isinstance(event_type, str):
        return None
    event_type = event_type.strip().lower()
    if event_type not in EVENT_TYPE_RANK:
        return None

    text = item.get("text")
    if not isinstance(text, str):
        return None
    text = text.strip()
    if event_type == "visual":
        text = strip_square_brackets(text)
    if not text:
        return None

    start = parse_timestamp(item.get("start_seconds"))
    if start is None:
        return None
    if max_duration_seconds is not None and max_duration_seconds > 0:
        start = min(start, max_duration_seconds)

    end = parse_timestamp(item.get("end_seconds"))
    if end is not None and end <= start:
        end = None
    if end is not None and max_duration_seconds is not None and max_duration_seconds > 0:
        end = min(end, max_duration_seconds)

    rounded_start = int(round(start))
    rounded_end = int(round(end)) if end is not None else None
    if rounded_end is not None and rounded_end <= rounded_start:
        rounded_end = None

    return TranscriptEvent(
        type=event_type,
        start=rounded_start,
        text=text,
        end=rounded_end,
    )


def strip_square_brackets(text: str) -> str:
    cleaned = text.strip()
    while True:
        match = BRACKET_WRAPPER.fullmatch(cleaned)
        if match is None:
            return cleaned.strip()
        cleaned = match.group(1).strip()


def format_transcript(events: list[TranscriptEvent]) -> str:
    lines: list[str] = []
    for event in events:
        text = f"[{event.text}]" if event.type == "visual" else event.text
        lines.append(f"[{format_timestamp(event.start)}] {text}")
    return "\n".join(lines)
