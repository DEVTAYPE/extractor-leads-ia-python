"""
Proveedor OpenAI — GPT-4o-mini (DEFAULT)

Para activar: LLM_PROVIDER=openai en .env (ya es el default)
"""

import json
import logging

from openai import OpenAI

from config import settings
from src.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)

# Precios GPT-4o-mini (USD por millon de tokens, Feb 2025)
_PRICE_INPUT_PER_M  = 0.150
_PRICE_OUTPUT_PER_M = 0.600


class OpenAIProvider(BaseLLMProvider):

    def __init__(self):
        self._client        = OpenAI(api_key=settings.OPENAI_API_KEY)
        self._model         = settings.LLM_MODEL
        self._last_cost_usd = 0.0

    def extract(self, system_prompt: str, user_prompt: str) -> dict:
        """
        Envia los prompts a GPT-4o-mini y retorna el JSON extraido.
        Usa response_format json_object para garantizar JSON valido.
        """
        response = self._client.chat.completions.create(
            model=self._model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
            temperature=0,       # determinismo maximo para extraccion
            max_tokens=1024,
        )

        # Calcular costo
        usage = response.usage
        self._last_cost_usd = (
            (usage.prompt_tokens     / 1_000_000) * _PRICE_INPUT_PER_M +
            (usage.completion_tokens / 1_000_000) * _PRICE_OUTPUT_PER_M
        )
        logger.debug(
            f"OpenAI | modelo={self._model} | "
            f"tokens={usage.prompt_tokens}in/{usage.completion_tokens}out | "
            f"costo=${self._last_cost_usd:.6f}"
        )

        raw_text = response.choices[0].message.content.strip()

        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as e:
            raise ValueError(f"OpenAI no devolvio JSON valido: {e}\nRespuesta: {raw_text[:300]}")

    def get_last_cost_usd(self) -> float:
        return self._last_cost_usd
