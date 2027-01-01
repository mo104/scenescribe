import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from google.genai import errors

from .formatting import (
    TranscriptFormatError,
    format_timestamp,
    format_transcript,
    normalize_events,
    parse_timestamp,
)
from .gemini_client import (
    AUTH_ERROR,
    GENERIC_ERROR,
    MODEL_ERROR,
    QUOTA_ERROR,
    REQUEST_ERROR,
    SERVER_ERROR,
    GeminiClient,
    GeminiServiceError,
    build_service_error,
    describe_api_error,
    run_sdk_call,
)
from .jobs import registry
from .prompts import DEFAULT_ANALYSIS_PROMPT, MANDATORY_INSTRUCTIONS, build_analysis_prompt
from .services import run_processing_job
from .settings_store import get_api_keys, load_local_settings, parse_api_keys
from .validators import (
    read_mp4_duration,
    safe_download_stem,
    validate_stored_video,
    validate_video_file,
)


def make_mp4_bytes(duration_seconds: float = 90.0, timescale: int = 1000) -> bytes:
    ftyp = (
        (16).to_bytes(4, "big")
        + b"ftyp"
        + b"isom"
        + (512).to_bytes(4, "big")
    )
    duration = int(round(duration_seconds * timescale))
    mvhd_payload = (
        b"\x00\x00\x00\x00"
        + (0).to_bytes(4, "big")
        + (0).to_bytes(4, "big")
        + timescale.to_bytes(4, "big")
        + duration.to_bytes(4, "big")
    )
    mvhd = (8 + len(mvhd_payload)).to_bytes(4, "big") + b"mvhd" + mvhd_payload
    moov = (8 + len(mvhd)).to_bytes(4, "big") + b"moov" + mvhd
    mdat = (8 + 16).to_bytes(4, "big") + b"mdat" + b"\x00" * 16
    return ftyp + moov + mdat


def make_upload(name: str = "sample.mp4", duration_seconds: float = 90.0, content_type: str = "video/mp4"):
    return SimpleUploadedFile(
        name,
        make_mp4_bytes(duration_seconds),
        content_type=content_type,
    )


class UploadValidationTests(TestCase):
    def setUp(self):
        registry.reset()

    def tearDown(self):
        registry.reset()

    def test_valid_mp4_is_accepted_and_duration_is_read(self):
        info = validate_video_file(make_upload(), 100 * 1024 * 1024)
        self.assertEqual(info.original_name, "sample.mp4")
        self.assertAlmostEqual(info.duration_seconds, 90.0)

    def test_unsupported_extension_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_video_file(make_upload("clip.mkv"), 100 * 1024 * 1024)

    def test_common_formats_are_accepted(self):
        samples = {
            "a.mov": make_mp4_bytes(),
            "a.webm": b"\x1a\x45\xdf\xa3" + b"0" * 20,
            "a.avi": b"RIFF0000AVI " + b"0" * 20,
            "a.flv": b"FLV" + b"0" * 20,
            "a.mpg": b"\x00\x00\x01\xba" + b"0" * 20,
        }
        for name, content in samples.items():
            with self.subTest(name=name):
                upload = SimpleUploadedFile(name, content, content_type="application/x-unknown")
                validate_video_file(upload, 100 * 1024 * 1024)

    def test_empty_file_is_rejected(self):
        empty = SimpleUploadedFile("empty.mp4", b"", content_type="video/mp4")
        with self.assertRaises(ValidationError):
            validate_video_file(empty, 100 * 1024 * 1024)

    def test_oversized_file_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_video_file(make_upload(), 64)

    def test_fake_mp4_content_is_rejected(self):
        fake = SimpleUploadedFile("fake.mp4", b"not a real video file", content_type="video/mp4")
        with self.assertRaises(ValidationError):
            validate_video_file(fake, 100 * 1024 * 1024)

    def test_stored_video_validation(self):
        path = Path(registry.add_upload(make_upload(), validate_video_file(make_upload(), 100 * 1024 * 1024)).path)
        self.assertAlmostEqual(validate_stored_video(path, 100 * 1024 * 1024), 90.0)
        path.write_bytes(b"broken")
        with self.assertRaises(ValidationError):
            validate_stored_video(path, 100 * 1024 * 1024)

    def test_mp4_duration_reader_handles_missing_moov(self):
        header = (16).to_bytes(4, "big") + b"ftyp" + b"isom" + (512).to_bytes(4, "big")
        import io

        self.assertIsNone(read_mp4_duration(io.BytesIO(header)))

    def test_download_stem_is_sanitized(self):
        self.assertEqual(safe_download_stem("../../My Clip! (1).mp4"), "My-Clip-1")
        self.assertEqual(safe_download_stem("...mp4"), "transcript")


class TranscriptFormattingTests(TestCase):
    def test_timestamp_formatting(self):
        self.assertEqual(format_timestamp(0), "00:00")
        self.assertEqual(format_timestamp(3.4), "00:03")
        self.assertEqual(format_timestamp(65), "01:05")
        self.assertEqual(format_timestamp(3661), "61:01")
        self.assertEqual(format_timestamp(-5), "00:00")

    def test_timestamp_parsing(self):
        self.assertEqual(parse_timestamp("01:05"), 65)
        self.assertEqual(parse_timestamp("00:01:05"), 65)
        self.assertEqual(parse_timestamp("12.5"), 12.5)
        self.assertEqual(parse_timestamp(9), 9)
        self.assertIsNone(parse_timestamp("-3"))
        self.assertIsNone(parse_timestamp("abc"))
        self.assertIsNone(parse_timestamp(True))

    def test_chronological_order_and_deterministic_tie_break(self):
        raw = {
            "events": [
                {"type": "speech", "start_seconds": 14, "text": "Today I will show you how the device works."},
                {"type": "visual", "start_seconds": 10, "text": "A person walks into the room and places a bag on the table."},
                {"type": "speech", "start_seconds": 3, "text": "Hello, welcome to the demonstration."},
                {"type": "speech", "start_seconds": 10, "text": "First, an overview."},
                {"type": "visual", "start_seconds": 10, "text": "The camera turns to the desk."},
            ]
        }
        result = format_transcript(normalize_events(raw))
        self.assertEqual(
            result.splitlines(),
            [
                "[00:03] Hello, welcome to the demonstration.",
                "[00:10] [A person walks into the room and places a bag on the table.]",
                "[00:10] [The camera turns to the desk.]",
                "[00:10] First, an overview.",
                "[00:14] Today I will show you how the device works.",
            ],
        )

    def test_visual_brackets_are_normalized_and_speech_is_untouched(self):
        raw = {
            "events": [
                {"type": "visual", "start_seconds": "00:01", "text": "[[A door opens.]]"},
                {"type": "speech", "start_seconds": "00:02", "text": "[unintelligible]"},
            ]
        }
        result = format_transcript(normalize_events(raw))
        self.assertIn("[A door opens.]", result)
        self.assertIn("[00:02] [unintelligible]", result)
        self.assertNotIn("[[", result)

    def test_timestamps_are_clamped_to_media_duration(self):
        raw = {
            "events": [
                {"type": "speech", "start_seconds": 999, "text": "Late words."},
                {"type": "visual", "start_seconds": 0, "text": "A room.", "end_seconds": 500},
            ]
        }
        events = normalize_events(raw, max_duration_seconds=45)
        self.assertEqual([event.start for event in events], [0, 45])
        self.assertEqual(events[0].end, 45)

    def test_malformed_responses_raise_format_error(self):
        for raw in [None, "text", {}, {"events": "bad"}, {"events": []}]:
            with self.subTest(raw=raw), self.assertRaises(TranscriptFormatError):
                normalize_events(raw)
        with self.assertRaises(TranscriptFormatError):
            normalize_events({"events": [{"type": "unknown", "start_seconds": 1, "text": "x"}]})

    def test_incomplete_events_are_skipped(self):
        raw = {
            "events": [
                {"type": "speech", "start_seconds": 1},
                {"type": "visual", "text": "No timestamp."},
                {"type": "speech", "start_seconds": 2, "text": "Valid words."},
            ]
        }
        events = normalize_events(raw)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].text, "Valid words.")


class PromptTests(TestCase):
    def test_default_prompt_and_mandatory_rules(self):
        prompt = build_analysis_prompt(None, None)
        self.assertIn(DEFAULT_ANALYSIS_PROMPT, prompt)
        self.assertIn(MANDATORY_INSTRUCTIONS, prompt)
        self.assertNotIn("video duration measured", prompt)

    def test_custom_prompt_gets_mandatory_rules_and_duration(self):
        prompt = build_analysis_prompt("Describe the scenes briefly.", 75.3)
        self.assertTrue(prompt.startswith("Describe the scenes briefly."))
        self.assertIn(MANDATORY_INSTRUCTIONS, prompt)
        self.assertIn("75.3 seconds", prompt)


class ErrorMappingTests(TestCase):
    def test_api_error_messages(self):
        self.assertEqual(describe_api_error(401), AUTH_ERROR)
        self.assertEqual(describe_api_error(403), AUTH_ERROR)
        self.assertEqual(describe_api_error(404), MODEL_ERROR)
        self.assertEqual(describe_api_error(429), QUOTA_ERROR)
        self.assertEqual(describe_api_error(400), REQUEST_ERROR)
        self.assertEqual(describe_api_error(503), SERVER_ERROR)
        self.assertEqual(describe_api_error(418), GENERIC_ERROR)

    def test_sdk_error_details_are_not_exposed(self):
        secret = "super-secret-api-key-value"
        api_error = errors.APIError(401, {"error": {"message": f"Invalid key {secret}"}})

        def failing_operation():
            raise api_error

        with self.assertRaises(GeminiServiceError) as context:
            run_sdk_call("test", failing_operation, secret)
        self.assertTrue(str(context.exception).startswith(AUTH_ERROR))
        self.assertNotIn(secret, str(context.exception))

    def test_invalid_key_reported_as_400_is_an_auth_error(self):
        api_error = errors.APIError(400, {"error": {"message": "API key not valid: abc123"}})
        error = build_service_error(api_error, "abc123")
        self.assertTrue(str(error).startswith(AUTH_ERROR))
        self.assertNotIn("abc123", str(error))
        self.assertTrue(error.try_next_key)

    def test_interactions_errors_keep_status_and_message(self):
        class NotFoundError(Exception):
            status_code = 404
            body = {"error": {"message": "models/x is not found."}}

        error = build_service_error(NotFoundError())
        self.assertIn(MODEL_ERROR, str(error))
        self.assertIn("HTTP 404: models/x is not found.", str(error))

    def test_timeout_is_passed_to_the_sdk_in_milliseconds(self):
        with patch("transcriber.gemini_client.genai.Client") as client_class:
            GeminiClient("key", "model")
        self.assertEqual(client_class.call_args.kwargs["http_options"].timeout, 600_000)

    def test_parse_api_keys(self):
        self.assertEqual(parse_api_keys(" k1, k2\u060c k3,,k1\n"), ["k1", "k2", "k3"])
        self.assertEqual(parse_api_keys("your-gemini-api-key-here"), [])


class ViewTests(TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp(prefix="scenescribe-test-"))
        self.env_file = directory / ".env"
        overrides = override_settings(
            SCENESCRIBE_LOCAL_SETTINGS_FILE=str(directory / "local_settings.json"),
            SCENESCRIBE_ENV_FILE=self.env_file,
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("GEMINI_API_KEY", None)
        registry.reset()

    def tearDown(self):
        registry.reset()

    def _save(self, **data):
        values = {"action": "save", "model": "gemini-helium", "custom_prompt": "Prompt."}
        values.update(data)
        return self.client.post(reverse("settings"), values)

    def test_several_keys_are_saved_and_shown_again(self):
        self.assertEqual(self._save(api_key="key-one, key-two").status_code, 302)
        self.assertEqual(get_api_keys(), ["key-one", "key-two"])
        page = self.client.get(reverse("settings"))
        self.assertContains(page, 'value="key-one, key-two"')
        self.assertContains(page, 'type="password"')
        self.assertContains(page, "Show API key")
        self.assertIn("no-store", page["Cache-Control"])
        self._save(api_key="")
        self.assertEqual(get_api_keys(), [])

    def test_env_key_is_shown_and_not_copied_on_save(self):
        self.env_file.write_text("\ufeffGEMINI_API_KEY=env-a,env-b\n", encoding="utf-8")
        self.assertContains(self.client.get(reverse("settings")), 'value="env-a, env-b"')
        self._save(api_key="env-a, env-b")
        self.assertEqual(load_local_settings()["api_key"], "")

    def test_model_is_a_dropdown(self):
        page = self.client.get(reverse("settings"))
        self.assertContains(page, '<select name="model"')
        self.assertContains(page, "gemini-3.8-flash")
        self.assertNotContains(page, "AI provider")

    def test_index_page(self):
        response = self.client.get(reverse("index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SceneScribe")
        self.assertContains(response, "Upload video")
        self.assertContains(response, "Run")
        self.assertContains(response, ".webm")
        self.assertContains(response, reverse("settings"))

    def test_settings_page_get(self):
        response = self.client.get(reverse("settings"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Settings")
        self.assertContains(response, "Restore default prompt")
        self.assertContains(response, "gemini-3.5-flash-lite")

    def test_settings_save_and_restore(self):
        self._save(custom_prompt="Custom instructions for this video.")
        self.assertContains(self.client.get(reverse("settings")), "Custom instructions for this video.")
        restore = self.client.post(reverse("settings"), {"action": "restore"})
        self.assertEqual(restore.status_code, 302)
        self.assertContains(self.client.get(reverse("settings")), DEFAULT_ANALYSIS_PROMPT[:80])

    def test_settings_validation_errors(self):
        response = self._save(model="not-a-model", custom_prompt="")
        self.assertContains(response, "Select a valid choice.")
        self.assertContains(response, "The analysis prompt cannot be empty.")

    def test_upload_valid_video(self):
        response = self.client.post(
            reverse("upload_video"),
            {"video": make_upload()},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["original_name"], "sample.mp4")
        self.assertAlmostEqual(data["duration_seconds"], 90.0)
        entry = registry.get_upload(data["upload_id"])
        self.assertIsNotNone(entry)
        self.assertEqual(len(entry.path.stem), 32)
        self.assertTrue(entry.path.name.endswith(".mp4"))
        self.assertNotIn("sample.mp4", entry.path.name)
        self.assertTrue(entry.path.exists())

    def test_upload_invalid_video(self):
        response = self.client.post(
            reverse("upload_video"),
            {"video": SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Unsupported video format", response.json()["error"])

    def test_upload_missing_file(self):
        response = self.client.post(reverse("upload_video"), {})
        self.assertEqual(response.status_code, 400)

    @override_settings(SCENESCRIBE_MAX_UPLOAD_BYTES=64)
    def test_upload_oversized_video(self):
        response = self.client.post(reverse("upload_video"), {"video": make_upload()})
        self.assertEqual(response.status_code, 400)
        self.assertIn("too large", response.json()["error"])

    def test_run_validation(self):
        response = self.client.post(reverse("run_processing"), data="not json", content_type="application/json")
        self.assertEqual(response.status_code, 400)

        response = self.client.post(reverse("run_processing"), data={}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            reverse("run_processing"),
            data=json.dumps({"upload_id": "missing"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

        upload = self.client.post(reverse("upload_video"), {"video": make_upload()}).json()
        response = self.client.post(
            reverse("run_processing"),
            data=json.dumps({"upload_id": upload["upload_id"]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("No Gemini API key", response.json()["error"])

    def test_status_unknown_job(self):
        response = self.client.get(reverse("job_status", args=["does-not-exist"]))
        self.assertEqual(response.status_code, 404)

    def test_method_restrictions(self):
        self.assertEqual(self.client.get(reverse("upload_video")).status_code, 405)
        self.assertEqual(self.client.get(reverse("run_processing")).status_code, 405)
        self.assertEqual(self.client.post(reverse("index")).status_code, 405)

    def test_csrf_protection_on_state_changing_requests(self):
        strict_client = Client(enforce_csrf_checks=True)
        response = strict_client.post(
            reverse("upload_video"),
            {"video": make_upload()},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(strict_client.post(reverse("settings"), {"action": "restore"}).status_code, 403)


class ServicePipelineTests(TestCase):
    def setUp(self):
        registry.reset()

    def tearDown(self):
        registry.reset()

    def _create_job(self):
        upload = make_upload()
        info = validate_video_file(upload, 100 * 1024 * 1024)
        entry = registry.add_upload(upload, info)
        return registry.start_job(entry), entry

    @patch("transcriber.services.GeminiClient")
    def test_pipeline_formats_and_completes(self, client_class):
        job, entry = self._create_job()
        fake_client = MagicMock()
        remote_file = MagicMock()
        remote_file.name = "files/remote-1"
        remote_file.uri = "https://example.invalid/remote-1"
        remote_file.mime_type = "video/mp4"
        fake_client.upload_video.return_value = remote_file
        fake_client.wait_until_active.return_value = remote_file
        fake_client.analyze_video.return_value = json.dumps(
            {
                "events": [
                    {"type": "visual", "start_seconds": 10, "text": "A person enters the room."},
                    {"type": "speech", "start_seconds": 3, "text": "Hello, welcome."},
                ]
            }
        )
        client_class.return_value = fake_client

        run_processing_job(job.job_id, entry.upload_id, ["fake-key"], "gemini-3.5-flash-lite", "")

        finished = registry.get_job(job.job_id)
        self.assertEqual(finished.status, "completed")
        self.assertEqual(
            finished.transcript,
            "[00:03] Hello, welcome.\n[00:10] [A person enters the room.]",
        )
        self.assertEqual(finished.event_count, 2)
        self.assertEqual(finished.download_name, "sample-transcript.txt")
        self.assertFalse(entry.path.exists())
        fake_client.delete_remote_file.assert_called_once_with("files/remote-1")

    @patch("transcriber.services.GeminiClient")
    def test_pipeline_handles_malformed_model_response(self, client_class):
        job, entry = self._create_job()
        fake_client = MagicMock()
        remote_file = MagicMock()
        remote_file.name = "files/remote-2"
        remote_file.uri = "https://example.invalid/remote-2"
        remote_file.mime_type = "video/mp4"
        fake_client.upload_video.return_value = remote_file
        fake_client.wait_until_active.return_value = remote_file
        fake_client.analyze_video.return_value = "not json at all"
        client_class.return_value = fake_client

        run_processing_job(job.job_id, entry.upload_id, ["fake-key"], "gemini-3.5-flash-lite", "")

        finished = registry.get_job(job.job_id)
        self.assertEqual(finished.status, "failed")
        self.assertIn("could not be read", finished.message)
        self.assertFalse(entry.path.exists())
        fake_client.delete_remote_file.assert_called_once()

    @patch("transcriber.services.GeminiClient")
    def test_pipeline_handles_api_error_without_leaking_secrets(self, client_class):
        job, entry = self._create_job()
        fake_client = MagicMock()
        fake_client.upload_video.side_effect = GeminiServiceError(AUTH_ERROR)
        client_class.return_value = fake_client

        run_processing_job(job.job_id, entry.upload_id, ["fake-key"], "gemini-3.5-flash-lite", "")

        finished = registry.get_job(job.job_id)
        self.assertEqual(finished.status, "failed")
        self.assertEqual(finished.message, AUTH_ERROR)
        self.assertFalse(entry.path.exists())

    @patch("transcriber.services.GeminiClient")
    def test_next_key_is_used_when_the_first_fails(self, client_class):
        job, entry = self._create_job()
        failing, working = MagicMock(), MagicMock()
        failing.upload_video.side_effect = GeminiServiceError(QUOTA_ERROR, try_next_key=True)
        working.upload_video.return_value.name = "files/remote-3"
        working.wait_until_active.return_value.uri = "https://example.invalid/3"
        working.analyze_video.return_value = json.dumps(
            {"events": [{"type": "speech", "start_seconds": 1, "text": "Hi."}]}
        )
        client_class.side_effect = [failing, working]

        run_processing_job(job.job_id, entry.upload_id, ["a", "b"], "model", "")

        self.assertEqual(registry.get_job(job.job_id).status, "completed")
        working.delete_remote_file.assert_called_once_with("files/remote-3")

    @patch("transcriber.services.get_api_keys", return_value=["fake-key"])
    def test_start_processing_rejects_second_concurrent_job(self, mock_key):
        job, entry = self._create_job()
        try:
            with self.assertRaises(ValidationError):
                from .services import start_processing

                start_processing(entry.upload_id)
        finally:
            registry.fail_job(job.job_id, "test cleanup")
