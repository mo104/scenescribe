DEFAULT_ANALYSIS_PROMPT = """Analyze this video and its audio together, and return a single chronological transcript.

Speech:
- Transcribe the spoken English words verbatim in the order they are spoken.
- Divide speech into short natural segments with approximate start and end timestamps.
- Preserve the speaker's exact wording. Do not summarize, paraphrase, translate, or correct the speech.
- If a passage cannot be understood, write "[unintelligible]" for that segment instead of guessing.

Visuals:
- Describe what is actually visible on screen at approximately 10-second intervals throughout the video.
- Add an extra description at any important scene change or meaningful visual event, even if it happens between the 10-second marks.
- Keep each description concise and factual: people, objects, setting, and visible actions.
- Do not repeat an identical description when the scene has not changed.

Accuracy:
- Distinguish direct observation from interpretation. If something is unclear, say that it is unclear.
- Never invent dialogue, timestamps, people, objects, actions, or scene details."""

MANDATORY_INSTRUCTIONS = """Required output rules (these always apply):
- Return only a JSON object matching the requested schema, with a single "events" array.
- Each event has "type" ("speech" or "visual"), "start_seconds" (number), "end_seconds" (number, only when known), and "text" (string).
- Use approximate segment timestamps in seconds measured from the start of the video. Word-level precision is not required and must not be implied.
- Put exact spoken words in "speech" events and concise visual descriptions in "visual" events.
- Do not include square brackets in "text"; the application adds brackets around visual descriptions.
- Do not add speaker labels, headings, commentary, or Markdown outside the JSON.
- Never invent speech, visual details, or timestamps. Mark unintelligible speech as unintelligible."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["speech", "visual"]},
                    "start_seconds": {"type": "number"},
                    "end_seconds": {"type": "number"},
                    "text": {"type": "string"},
                },
                "required": ["type", "start_seconds", "text"],
            },
        }
    },
    "required": ["events"],
}


def build_analysis_prompt(custom_prompt: str | None, duration_seconds: float | None) -> str:
    base_prompt = (custom_prompt or "").strip() or DEFAULT_ANALYSIS_PROMPT
    sections = [base_prompt, MANDATORY_INSTRUCTIONS]
    if duration_seconds is not None and duration_seconds > 0:
        sections.append(
            f"The video duration measured from the file is {duration_seconds:.1f} seconds. "
            "Keep all timestamps within this duration."
        )
    return "\n\n".join(sections)
