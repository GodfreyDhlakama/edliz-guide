"""Google Gemini provider (free tier) - the default, used when AI_PROVIDER=gemini.

GEMINI_MODEL may list several models separated by commas. They are tried in order: if one is busy (503), out of free
quota (429) or not available to this key (404), the next one answers, so users are not left waiting.
"""
import logging

from google import genai
from google.genai import errors, types

from . import AIUnavailable, Answer

log = logging.getLogger("edliz.gemini")
RETRY_NEXT = {404, 429, 500, 503, 504}


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise AIUnavailable("GEMINI_API_KEY is not set.")
        self.models = [m.strip() for m in model.split(",") if m.strip()]
        self.model = self.models[0]
        # 20 seconds per model and no hidden retries: fall through to the next model instead of hanging
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=20_000, retry_options=types.HttpRetryOptions(attempts=1)))

    def generate(self, system: str, user: str) -> Answer:
        last_error: Exception | None = None
        for model in self.models:
            try:
                response = self.client.models.generate_content(
                    model=model,
                    contents=user,
                    config=types.GenerateContentConfig(system_instruction=system, temperature=0.1, max_output_tokens=4096),
                )
            except errors.APIError as e:
                last_error = e
                if getattr(e, "code", None) in RETRY_NEXT:
                    log.warning("gemini model %s unavailable (%s), trying the next one", model, getattr(e, "code", "?"))
                    continue
                raise AIUnavailable(f"The AI service rejected the request ({getattr(e, 'code', 'error')}).") from e
            except Exception as e:  # timeouts and network failures
                last_error = e
                log.warning("gemini model %s failed (%s), trying the next one", model, type(e).__name__)
                continue
            text = (response.text or "").strip()
            if not text:
                return Answer(text="The AI could not answer this question. Please use the search results and the EDLIZ text directly.",
                              provider=self.name, model=model, refused=True)
            return Answer(text=text, provider=self.name, model=model)
        code = getattr(last_error, "code", None)
        if code == 429:
            raise AIUnavailable("The free AI quota is used up for now. Please try again later.") from last_error
        raise AIUnavailable("The AI service is busy right now. Please try again in a minute.") from last_error
