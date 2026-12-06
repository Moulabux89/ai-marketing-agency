"""AI model providers.

Every provider offers the same method, complete(). To add a real model
(OpenAI, Anthropic, a local Ollama model...) write one small class and add it
to PROVIDERS. Nothing else in the project has to change.
"""
from dataclasses import dataclass
from typing import Protocol

import httpx

from ..config import get_settings


class LlmError(Exception):
    """Base class for AI-related failures."""


class ProviderError(LlmError):
    """One provider failed (down, bad answer, no price configured)."""


class AllProvidersFailed(LlmError):
    pass


class BudgetExceeded(LlmError):
    pass


@dataclass
class Completion:
    text: str
    tokens_in: int
    tokens_out: int


class Provider(Protocol):
    def complete(self, model: str, system: str, prompt: str) -> Completion: ...


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


class MockProvider:
    """A stand-in that produces clearly labelled placeholder text.

    It exists so the whole system can be built and tested without paying for
    an AI service. It does NOT produce real marketing advice.
    """

    def complete(self, model: str, system: str, prompt: str) -> Completion:
        first_line = prompt.strip().splitlines()[0] if prompt.strip() else ""
        text = ("[MOCK OUTPUT - no real AI model was used]\n"
                f"Task received: {first_line[:200]}\n"
                "Connect a real provider to get real content.")
        return Completion(text, estimate_tokens(system + prompt), estimate_tokens(text))


class OllamaProvider:
    """Runs a model on this computer through Ollama (https://ollama.com).

    Free: no key, no per-token price. The cost is your computer's time, and the
    first call after a pause is slow because the model has to load.
    """

    def complete(self, model: str, system: str, prompt: str) -> Completion:
        settings = get_settings()
        body = {"model": model, "stream": False,
                "options": {"num_predict": settings.ollama_max_output_tokens, "temperature": 0.2},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        try:
            # trust_env=False: ignore proxy settings, this is a call to your own computer
            with httpx.Client(timeout=settings.ollama_timeout_seconds, trust_env=False) as client:
                response = client.post(settings.ollama_url.rstrip("/") + "/api/chat", json=body)
        except httpx.TimeoutException:
            raise ProviderError("Ollama took too long to answer")
        except httpx.HTTPError:
            raise ProviderError("Ollama is not reachable. Is it running?")
        if response.status_code == 404:
            raise ProviderError(f"Ollama does not have the model '{model}'. Run: ollama pull {model}")
        if response.status_code != 200:
            raise ProviderError(f"Ollama returned error {response.status_code}")
        try:
            data = response.json()
            text = data["message"]["content"].strip()
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError("Ollama sent an answer in an unexpected format")
        if not text:
            raise ProviderError("Ollama returned an empty answer")
        # Ollama reports exact token counts; fall back to an estimate if absent.
        tokens_in = data.get("prompt_eval_count")
        tokens_out = data.get("eval_count")
        return Completion(
            text,
            tokens_in if isinstance(tokens_in, int) else estimate_tokens(system + prompt),
            tokens_out if isinstance(tokens_out, int) else estimate_tokens(text))


PROVIDERS: dict[str, Provider] = {"mock": MockProvider(), "ollama": OllamaProvider()}

# Providers that run on your own computer: no per-token price, any model name.
LOCAL_PROVIDERS = {"ollama"}

# Price per 1 million tokens in US dollars: (input, output).
# The "mock-paid" price is invented, only so budget limits can be tested.
# Real prices must be copied from the provider's price page when added.
PRICES: dict[tuple[str, str], tuple[float, float]] = {
    ("mock", "mock-free"): (0.0, 0.0),
    ("mock", "mock-paid"): (100.0, 200.0),
}


def cost_micro_usd(provider: str, model: str, tokens_in: int, tokens_out: int) -> int:
    """Cost in millionths of a dollar. (USD per 1M tokens x tokens = micro-USD.)"""
    if provider in LOCAL_PROVIDERS:
        return 0
    try:
        price_in, price_out = PRICES[(provider, model)]
    except KeyError:
        raise ProviderError(f"No price configured for {provider}/{model}")
    return round(tokens_in * price_in + tokens_out * price_out)
