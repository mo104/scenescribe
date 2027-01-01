import logging
import time

from django.conf import settings
from google import genai
from google.genai import errors, types

from .prompts import RESPONSE_SCHEMA

logger = logging.getLogger(__name__)

AUTH_ERROR = (
    "Gemini rejected the API key. Check the key on the Settings page."
)
MODEL_ERROR = (
    "The selected Gemini model is not available to this API key. "
    "Choose another model in Settings."
)
QUOTA_ERROR = (
    "Gemini rate limit or quota reached. Wait a while, or add another API key."
)
REQUEST_ERROR = "Gemini rejected the request."
SERVER_ERROR = "Gemini is temporarily unavailable. Please try again shortly."
CONNECTION_ERROR = (
    "Could not reach Gemini. Check your internet connection and try again."
)
GENERIC_ERROR = "Gemini could not complete the analysis."
FILE_PROCESSING_ERROR = "Gemini could not process this video file."
FILE_TIMEOUT_ERROR = "Timed out while waiting for Gemini to process the video."
MAX_DETAIL_LENGTH = 400


class GeminiServiceError(Exception):
    def __init__(self, message: str, try_next_key: bool = False):
        super().__init__(message)
        self.try_next_key = try_next_key


def describe_api_error(code: int | None, detail: str = "") -> str:
    lowered = detail.lower()
    # Gemini reports an invalid key as HTTP 400, not 401.
    if code in (401, 403) or (code == 400 and ("api key" in lowered or "api_key" in lowered)):
        return AUTH_ERROR
    if code == 404:
        return MODEL_ERROR
    if code == 429:
        return QUOTA_ERROR
    if code == 400:
        return REQUEST_ERROR
    if code is not None and code >= 500:
        return SERVER_ERROR
    return GENERIC_ERROR


def redact(text: str, api_key: str = "") -> str:
    if api_key:
        text = text.replace(api_key, "[API key]")
    text = " ".join(text.split())
    if len(text) > MAX_DETAIL_LENGTH:
        text = text[:MAX_DETAIL_LENGTH] + "..."
    return text


def build_service_error(exc: Exception, api_key: str = "") -> GeminiServiceError:
    """Turn any SDK exception into a readable message that names the real cause."""
    # files.* raises errors.APIError (.code); interactions.* raises its own
    # hierarchy (.status_code), so both are read here.
    if isinstance(exc, errors.APIError):
        code, detail = exc.code, exc.message or str(exc)
    else:
        code = getattr(exc, "status_code", None)
        body = getattr(exc, "body", None)
        inner = body.get("error") if isinstance(body, dict) else None
        detail = (inner or {}).get("message") if isinstance(inner, dict) else None
        detail = detail or str(exc)
    detail = redact(detail or "", api_key)

    name = type(exc).__name__
    is_connection = code is None and (
        isinstance(exc, (TimeoutError, ConnectionError))
        or "Timeout" in name
        or "Connect" in name
        or type(exc).__module__.startswith("httpx")
    )
    message = CONNECTION_ERROR if is_connection else describe_api_error(code, detail)
    label = f"HTTP {code}" if code is not None else name
    return GeminiServiceError(
        f"{message} Details: {label}: {detail or 'no further information'}",
        try_next_key=message in (AUTH_ERROR, QUOTA_ERROR, MODEL_ERROR),
    )


def run_sdk_call(action: str, func, api_key: str = ""):
    try:
        return func()
    except Exception as exc:
        error = build_service_error(exc, api_key)
        logger.warning("Gemini failure in %s: %s", action, error)
        raise error from None


class GeminiClient:
    def __init__(self, api_key: str, model: str):
        self.model = model
        self.api_key = api_key
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                # HttpOptions.timeout is in milliseconds.
                timeout=settings.SCENESCRIBE_API_TIMEOUT_SECONDS * 1000,
                retry_options=types.HttpRetryOptions(attempts=3),
            ),
        )

    def _call(self, action: str, func):
        return run_sdk_call(action, func, self.api_key)

    def upload_video(self, path, mime_type: str):
        return self._call(
            "files.upload",
            lambda: self.client.files.upload(
                file=str(path),
                config=types.UploadFileConfig(mime_type=mime_type),
            ),
        )

    def wait_until_active(self, file_name: str, on_state_change):
        deadline = time.monotonic() + settings.SCENESCRIBE_FILE_POLL_TIMEOUT_SECONDS
        last_state = None
        remote_file = None
        while time.monotonic() < deadline:
            remote_file = self._call(
                "files.get",
                lambda: self.client.files.get(name=file_name),
            )
            state = getattr(getattr(remote_file, "state", None), "name", None)
            if state != last_state:
                last_state = state
                if state == "ACTIVE":
                    on_state_change("active")
                elif state == "PROCESSING":
                    on_state_change("processing")
            if state == "ACTIVE":
                return remote_file
            if state == "FAILED":
                logger.warning("Gemini remote file entered FAILED state.")
                raise GeminiServiceError(FILE_PROCESSING_ERROR)
            time.sleep(settings.SCENESCRIBE_FILE_POLL_INTERVAL_SECONDS)
        raise GeminiServiceError(FILE_TIMEOUT_ERROR)

    def analyze_video(self, remote_file, prompt: str, mime_type: str) -> str:
        video_part = {
            "type": "video",
            "uri": remote_file.uri,
            "mime_type": mime_type,
        }
        text_part = {"type": "text", "text": prompt}
        interaction = self._call(
            "interactions.create",
            lambda: self.client.interactions.create(
                model=self.model,
                input=[video_part, text_part],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": RESPONSE_SCHEMA,
                },
            ),
        )
        output_text = getattr(interaction, "output_text", None) or ""
        if not isinstance(output_text, str) or not output_text.strip():
            status = getattr(interaction, "status", None)
            logger.warning("Empty Gemini analysis output; status=%s", status)
            raise GeminiServiceError(
                f"Gemini returned no transcript for this video. Details: status {status}."
            )
        return output_text

    def delete_remote_file(self, file_name: str) -> None:
        try:
            self.client.files.delete(name=file_name)
        except Exception as exc:
            logger.info("Could not delete remote Gemini file: %s", type(exc).__name__)
