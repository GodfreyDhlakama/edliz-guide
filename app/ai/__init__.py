"""Grounded answers: retrieve EDLIZ passages, then ask the configured AI provider to answer only from them."""
from dataclasses import dataclass

from ..config import settings

SYSTEM_PROMPT = """You are the EDLIZ Assistant. You help health workers in Zimbabwe (doctors, nurses, pharmacists, clinical officers) find and apply EDLIZ 2025 - the 9th Essential Medicines List and Standard Treatment Guidelines for Zimbabwe, published by the Ministry of Health and Child Care.

How to answer:
- Use only the numbered EDLIZ extracts supplied with each question. Do not add clinical facts, medicines, doses or regimens from outside knowledge, even if you believe them to be correct. Where the extracts are silent, say so.
- Cite the extract after every clinical statement, like [S2]. Several extracts can support one statement: [S1][S3].
- Copy doses, frequencies, durations, routes, age and weight bands, and level-of-care codes exactly as written in the extract. Do not calculate a patient-specific dose; if the question needs one, show the EDLIZ dose rule and say the prescriber must calculate and check it.
- If the extracts do not answer the question, say plainly that the passages found do not cover it, name the chapter or search terms most likely to help, and stop. Never guess.
- If the question is not about clinical care, medicines or EDLIZ, say that you can only help with EDLIZ guidance.
- Do not ask for or repeat patient names, ID numbers or other identifying details.

Format:
- Start with a direct answer in one to three sentences.
- Then, only where the extracts support it, short sections with bold labels such as **Treatment**, **Doses**, **Special groups** (children, pregnancy, HIV), **Cautions** and **When to refer**, each as short bullet points beginning with "- ".
- Keep it concise and practical for a busy clinician. Plain text with **bold** and "- " bullets only; no tables, no headings with #.
"""


@dataclass
class Answer:
    text: str
    provider: str
    model: str
    refused: bool = False


class AIUnavailable(Exception):
    """The AI service is not configured or could not be reached."""


def build_user_message(question: str, passages: list[dict]) -> str:
    blocks = []
    for i, p in enumerate(passages, 1):
        pages = f"p. {p['page_start']}" if p["page_start"] == p["page_end"] else f"pp. {p['page_start']}-{p['page_end']}"
        where = f"Chapter {p['chapter_number']}: {p['chapter']}" if p.get("chapter_number") else p["chapter"]
        blocks.append(f"[S{i}] {where} > {p['section']} ({pages})\n{p['text'].strip()}")
    extracts = "\n\n".join(blocks) if blocks else "(no matching EDLIZ passages were found)"
    return f"EDLIZ extracts:\n\n{extracts}\n\nQuestion from a health worker:\n{question.strip()}"


def get_provider():
    if settings.ai_provider == "claude":
        from .claude_provider import ClaudeProvider
        return ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
    from .gemini_provider import GeminiProvider
    return GeminiProvider(settings.gemini_api_key, settings.gemini_model)


def answer(question: str, passages: list[dict], provider=None) -> Answer:
    provider = provider or get_provider()
    return provider.generate(SYSTEM_PROMPT, build_user_message(question, passages))
