"""
Proveedor Anthropic — Claude 3 Haiku (ALTERNATIVA)

Para activar:
  Opcion A: LLM_PROVIDER=anthropic en .env
  Opcion B: en config/settings.py cambiar LLM_PROVIDER = "anthropic"

Requiere: ANTHROPIC_API_KEY en .env
"""

import json
import logging

# from anthropic import Anthropic   # descomentar si LLM_PROVIDER=anthropic

from config import settings
from src.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)

# Precios Claude 3 Haiku (USD por millon de tokens, Feb 2025)
_PRICE_INPUT_PER_M  = 0.250
_PRICE_OUTPUT_PER_M = 1.250


class AnthropicProvider(BaseLLMProvider):

    def __init__(self):
        # Importacion lazy para no requerir el paquete si no se usa
        try:
            from anthropic import Anthropic
        except ImportError:
            raise ImportError(
                "El paquete 'anthropic' no esta instalado. "
                "Ejecuta: pip install anthropic"
            )
        self._client        = Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        self._model         = settings.LLM_MODEL
        self._last_cost_usd = 0.0

    def extract(self, system_prompt: str, user_prompt: str) -> dict:
        """
        Envia los prompts a Claude 3 Haiku y retorna el JSON extraido.
        """
        message = self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_prompt},
            ],
        )

        # Calcular costo
        usage = message.usage
        self._last_cost_usd = (
            (usage.input_tokens  / 1_000_000) * _PRICE_INPUT_PER_M +
            (usage.output_tokens / 1_000_000) * _PRICE_OUTPUT_PER_M
        )
        logger.debug(
            f"Anthropic | modelo={self._model} | "
            f"tokens={usage.input_tokens}in/{usage.output_tokens}out | "
            f"costo=${self._last_cost_usd:.6f}"
        )

        raw_text = message.content[0].text.strip()

        # Claude a veces envuelve el JSON en ```json ... ```
        if raw_text.startswith("```"):
            raw_text = raw_text.split("```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
            raw_text = raw_text.strip()

        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as e:
            raise ValueError(f"Anthropic no devolvio JSON valido: {e}\nRespuesta: {raw_text[:300]}")

    def get_last_cost_usd(self) -> float:
        return self._last_cost_usd
