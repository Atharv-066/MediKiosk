"""Optional translation adapter.

The clinical intake backend remains usable when the external translation
provider is not configured. In that case the original text is returned so
that the application can continue in its fallback language without pretending
that translation occurred.
"""

import os

from dotenv import load_dotenv

try:
    from openai import OpenAI
except ImportError:  # Keep the rest of the prototype runnable without the SDK.
    OpenAI = None

load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=api_key) if api_key and OpenAI is not None else None


def translate_text(text: str, target_language: str) -> str:
    """Translate intake text when configured; otherwise return source text."""
    if not text or not text.strip():
        return ""
    if target_language.strip().lower() in {"english", "en", "en-in"}:
        return text
    if client is None:
        return text

    prompt = f"""
Translate the following clinical intake text into {target_language}.

Rules:
- Preserve the exact medical meaning.
- Do not add information.
- Do not diagnose the patient.
- Do not give medical advice.
- Use simple, natural language suitable for a patient.
- Keep medical terms understandable.
- Return only the translated text.

Text:
{text}
"""
    try:
        response = client.responses.create(
            model=os.getenv("OPENAI_TRANSLATION_MODEL", "gpt-4o-mini"),
            input=prompt,
        )
        translated = (response.output_text or "").strip()
        return translated or text
    except Exception:
        return text
