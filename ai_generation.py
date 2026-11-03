"""Bounded Gemini retries and model fallback; no database writes here."""
import logging
import time
import httpx
from google import genai
from google.genai import errors, types

logger = logging.getLogger(__name__)
RETRYABLE = {408, 429, 500, 502, 503, 504}


class GenerationUnavailable(Exception):
    """All configured models failed temporarily or were unavailable."""


class GenerationConfigurationError(Exception):
    """The provider rejected credentials or request configuration."""


def generate_with_fallback(api_key, primary, fallback, prompt):
    models = list(dict.fromkeys(m.strip().removeprefix('models/')
                               for m in (primary, fallback) if m and m.strip()))
    # Four requests at most, 20 seconds each, plus two short backoffs.
    # Disable SDK retries so they cannot multiply this application's attempts.
    with genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=20000, retry_options=types.HttpRetryOptions(attempts=1))) as client:
        for model_index, model in enumerate(models):
            for attempt in range(2):
                try:
                    return client.models.generate_content(
                        model=model, contents=prompt,
                        config={'temperature': 0.7, 'response_mime_type': 'application/json'},
                    )
                except errors.APIError as exc:
                    code = exc.code
                    # Log status and model only, never provider text/credentials.
                    logger.warning('Gemini request failed model=%s attempt=%s status=%s',
                                   model, attempt + 1, code)
                    if code == 404:
                        break  # Retrying a retired/inaccessible model cannot help.
                    if code not in RETRYABLE:
                        raise GenerationConfigurationError() from exc
                except httpx.TransportError as exc:
                    logger.warning('Gemini transport failure model=%s attempt=%s type=%s',
                                   model, attempt + 1, type(exc).__name__)
                if attempt == 0:
                    time.sleep(1 + model_index)
    raise GenerationUnavailable()
