import json
import logging

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import SettingsForm, UploadVideoForm
from .jobs import registry
from .prompts import DEFAULT_ANALYSIS_PROMPT
from .services import start_processing, status_payload
from .settings_store import (
    get_completion_sound_enabled,
    get_env_api_keys,
    keys_come_from_env,
    load_local_settings,
    parse_api_keys,
    save_local_settings,
)

logger = logging.getLogger(__name__)


def mark_invalid_fields(form) -> None:
    for name, field in form.fields.items():
        if form.errors.get(name):
            field.widget.attrs["aria-invalid"] = "true"
            help_id = "id_api_key_help" if name == "api_key" else None
            described_by = f"{help_id} " if help_id else ""
            field.widget.attrs["aria-describedby"] = f"{described_by}id_{name}_errors"


@require_GET
def index(request):
    return render(
        request,
        "transcriber/index.html",
        {
            "form": UploadVideoForm(),
            "max_upload_bytes": settings.SCENESCRIBE_MAX_UPLOAD_BYTES,
            "completion_sound_enabled": get_completion_sound_enabled(),
        },
    )


@require_POST
def upload_video(request):
    form = UploadVideoForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = [
            error for field_errors in form.errors.values() for error in field_errors
        ]
        return JsonResponse({"error": " ".join(errors)}, status=400)
    try:
        entry = registry.add_upload(form.cleaned_data["video"], form.video_info)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    return JsonResponse(
        {
            "upload_id": entry.upload_id,
            "original_name": entry.original_name,
            "size_bytes": entry.size_bytes,
            "duration_seconds": entry.duration_seconds,
        }
    )


@require_POST
def run_processing(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return JsonResponse({"error": "Invalid processing request."}, status=400)
    upload_id = payload.get("upload_id") if isinstance(payload, dict) else None
    if not isinstance(upload_id, str) or not upload_id:
        return JsonResponse({"error": "No uploaded video was selected."}, status=400)
    try:
        job = start_processing(upload_id)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    except Exception:
        logger.exception("Unexpected error while starting a processing job.")
        return JsonResponse(
            {"error": "Could not start processing. Please try again."}, status=500
        )
    response = JsonResponse({"job_id": job.job_id, "stage": job.stage}, status=202)
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def job_status(request, job_id):
    job = registry.get_job(job_id)
    if job is None:
        return JsonResponse(
            {"error": "This processing job was not found."}, status=404
        )
    response = JsonResponse(status_payload(job))
    response["Cache-Control"] = "no-store"
    return response


@never_cache
@require_http_methods(["GET", "POST"])
def settings_view(request):
    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "restore":
            values = load_local_settings()
            values["custom_prompt"] = DEFAULT_ANALYSIS_PROMPT
            save_local_settings(values)
            messages.success(request, "Default prompt restored.")
            return redirect("settings")

        form = SettingsForm(request.POST)
        if form.is_valid():
            values = load_local_settings()
            values["model"] = form.cleaned_data["model"]
            values["custom_prompt"] = form.cleaned_data["custom_prompt"]
            values["completion_sound"] = form.cleaned_data["completion_sound"]
            submitted = form.cleaned_data["api_key"]
            # Unchanged keys that came from .env stay in .env only.
            if keys_come_from_env() and parse_api_keys(submitted) == get_env_api_keys():
                submitted = ""
            values["api_key"] = submitted
            save_local_settings(values)
            messages.success(request, "Settings saved.")
            return redirect("settings")
    else:
        form = SettingsForm(initial=SettingsForm.initial_from_settings())

    form.fields["api_key"].widget.attrs["aria-describedby"] = "id_api_key_help"
    mark_invalid_fields(form)

    return render(
        request,
        "transcriber/settings.html",
        {"form": form, "keys_from_env": keys_come_from_env()},
    )
