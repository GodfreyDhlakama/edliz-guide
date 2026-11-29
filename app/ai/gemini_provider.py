"""Google Gemini provider (free tier) - the default, used when AI_PROVIDER=gemini."""
from google import genai
from google.genai import errors, types

from . import AIUnavailable, Answer


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise AIUnavailable("GEMINI_API_KEY is not set.")
        self.model = model
        self.client = genai.Client(api_key=api_key)

    def generate(self, system: str, user: str) -> Answer:
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=user,
                config=types.GenerateContentConfig(system_instruction=system, temperature=0.1, max_output_tokens=4096),
            )
        except errors.ClientError as e:
            if getattr(e, "code", None) == 429:
                raise AIUnavailable("The free AI quota is used up for now. Please try again later.") from e
            raise AIUnavailable(f"The AI service rejected the request ({getattr(e, 'code', 'error')}).") from e
        except errors.APIError as e:
            raise AIUnavailable("The AI service is having problems. Please try again shortly.") from e
        except Exception as e:  # network failures surface as various exception types
            raise AIUnavailable("Could not reach the AI service.") from e

        text = (response.text or "").strip()
        if not text:
            return Answer(text="The AI could not answer this question. Please use the search results and the EDLIZ text directly.",
                          provider=self.name, model=self.model, refused=True)
        return Answer(text=text, provider=self.name, model=self.model)
