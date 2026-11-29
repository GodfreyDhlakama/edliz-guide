"""Claude (Anthropic) provider - used when AI_PROVIDER=claude."""
import anthropic

from . import AIUnavailable, Answer


class ClaudeProvider:
    name = "claude"

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise AIUnavailable("ANTHROPIC_API_KEY is not set.")
        self.model = model
        self.client = anthropic.Anthropic(api_key=api_key, timeout=90.0, max_retries=2)

    def generate(self, system: str, user: str) -> Answer:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                # If a safety classifier declines, the API retries on a suitable fallback model in the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "medium"},
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.AuthenticationError as e:
            raise AIUnavailable("The Claude API key is not valid.") from e
        except anthropic.RateLimitError as e:
            raise AIUnavailable("The AI service is busy. Please try again in a minute.") from e
        except anthropic.APIStatusError as e:
            raise AIUnavailable(f"The AI service returned an error ({e.status_code}).") from e
        except anthropic.APIConnectionError as e:
            raise AIUnavailable("Could not reach the AI service.") from e

        if response.stop_reason == "refusal":
            return Answer(
                text="The AI could not answer this question. Please use the search results and the EDLIZ text directly.",
                provider=self.name, model=response.model, refused=True,
            )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        return Answer(text=text, provider=self.name, model=response.model)
