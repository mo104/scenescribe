from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from .prompts import DEFAULT_ANALYSIS_PROMPT
from .settings_store import get_api_keys, load_local_settings, parse_api_keys
from .validators import ACCEPT_ATTRIBUTE, validate_video_file


class UploadVideoForm(forms.Form):
    video = forms.FileField(
        label="Video file",
        widget=forms.FileInput(attrs={"accept": ACCEPT_ATTRIBUTE}),
    )

    def clean_video(self):
        uploaded_file = self.cleaned_data["video"]
        self.video_info = validate_video_file(
            uploaded_file, settings.SCENESCRIBE_MAX_UPLOAD_BYTES
        )
        return uploaded_file


class SettingsForm(forms.Form):
    api_key = forms.CharField(
        label="Gemini API keys",
        required=False,
        widget=forms.PasswordInput(
            render_value=True,
            attrs={"autocomplete": "off", "spellcheck": "false", "dir": "ltr"},
        ),
    )
    model = forms.ChoiceField(label="Gemini model")
    custom_prompt = forms.CharField(
        label="Analysis prompt",
        widget=forms.Textarea(attrs={"rows": 12}),
        error_messages={"required": "The analysis prompt cannot be empty."},
    )
    completion_sound = forms.BooleanField(
        label="Play a short tone when processing completes",
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        models = list(settings.SCENESCRIBE_MODELS)
        # Keep a previously saved model selectable even if it is not listed.
        saved = load_local_settings()["model"].strip()
        if saved and saved not in models:
            models.append(saved)
        self.fields["model"].choices = [(name, name) for name in models]

    @classmethod
    def initial_from_settings(cls) -> dict:
        values = load_local_settings()
        return {
            "api_key": ", ".join(get_api_keys()),
            "model": values["model"] or settings.SCENESCRIBE_DEFAULT_MODEL,
            "custom_prompt": values["custom_prompt"] or DEFAULT_ANALYSIS_PROMPT,
            "completion_sound": values["completion_sound"],
        }

    def clean_api_key(self) -> str:
        keys = parse_api_keys(self.cleaned_data["api_key"])
        if not all(key.isascii() and key.isprintable() for key in keys):
            raise ValidationError("API keys can contain only English letters, digits and symbols.")
        return ", ".join(keys)

    def clean_custom_prompt(self) -> str:
        prompt = self.cleaned_data["custom_prompt"].strip()
        if not prompt:
            raise ValidationError("The analysis prompt cannot be empty.")
        return prompt
