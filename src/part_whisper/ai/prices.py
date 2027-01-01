"""Prices of paid providers, to estimate what a request costs.

Looked up on 2027-01-01, in US dollars per million tokens, standard processing:
- https://platform.claude.com/docs/en/about-claude/pricing
- https://developers.openai.com/api/docs/pricing

The price of another model is unknown. The app then asks before every request and says so.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Price:
    input: float
    output: float

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.input + output_tokens * self.output) / 1_000_000


FREE = Price(0.0, 0.0)

ANTHROPIC: dict[str, Price] = {
    "claude-opus-5-6": Price(4, 20),
    "claude-opus-5-5": Price(4, 20),
    "claude-opus-5": Price(5, 25),
    "claude-sonnet-5-6": Price(2, 10),
    "claude-sonnet-5-5": Price(2, 10),
    "claude-sonnet-5": Price(2, 10),
    "claude-haiku-5-5": Price(0.1, 0.5),
    "claude-haiku-4-5": Price(1, 5),
}
OPENAI: dict[str, Price] = {
    "gpt-6.2-sol": Price(2, 10),
    "gpt-6.1-sol": Price(2, 10),
    "gpt-6-sol": Price(2, 10),
    "gpt-6.1-terra": Price(1, 5),
    "gpt-6-luna": Price(0.1, 0.5),
    "gpt-5.5": Price(5, 30),
    "gpt-5.4": Price(2.5, 15),
    "gpt-5.4-mini": Price(0.75, 4.5),
    "gpt-5.4-nano": Price(0.2, 1.25),
}


def tokens_in(text: str) -> int:
    """A careful guess. Current tokenizers need about one token for three characters of JSON."""
    return len(text.encode()) // 3 + 1


def in_words(usd: float) -> str:
    return f"${usd:.2f}" if usd >= 0.1 else f"${usd:.3f}"
