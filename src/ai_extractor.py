"""
Fase 3 -- Motor de Extraccion con IA

Interfaz unica que toma texto limpio del crawler y retorna un LeadSchema validado.
El proveedor (OpenAI / Anthropic) se selecciona via LLM_PROVIDER en .env.

Uso:
    from src.ai_extractor import extract_lead_data
    lead = extract_lead_data(texto_del_crawler)
    print(lead.nombre_dueno)
    print(lead.email_personal)
"""

import logging
from pydantic import ValidationError

from config import settings
from config.prompts import EXTRACTION_SYSTEM, build_user_prompt
from schemas.lead import LeadSchema
from src.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)

# Acumulador de costo por sesion
_session_cost_usd: float = 0.0


# ── Selector de proveedor ─────────────────────────────────────────────────────

def get_provider() -> BaseLLMProvider:
    """
    Retorna una instancia del proveedor activo segun LLM_PROVIDER en .env.

    Para cambiar de proveedor:
      Opcion A (recomendada): editar LLM_PROVIDER en .env
      Opcion B: comentar/descomentar las lineas de import abajo

    ---- Opcion B: comentar/descomentar ----
    """
    # from src.providers.openai_provider import OpenAIProvider       # DEFAULT
    # from src.providers.anthropic_provider import AnthropicProvider

    if settings.LLM_PROVIDER == "anthropic":
        from src.providers.anthropic_provider import AnthropicProvider
        return AnthropicProvider()

    # Default: OpenAI
    from src.providers.openai_provider import OpenAIProvider
    return OpenAIProvider()


# ── Extractor principal ───────────────────────────────────────────────────────

def extract_lead_data(
    text: str,
    lead_context: dict | None = None,
) -> LeadSchema:
    """
    Extrae datos estructurados del texto de un sitio web usando IA.

    Args:
        text:          Texto limpio del crawler (Fase 2).
        lead_context:  Dict opcional con datos ya conocidos de Fase 1
                       (nombre, direccion, telefono, etc.) para pre-rellenar
                       el schema antes de la validacion.

    Returns:
        LeadSchema con los campos extraidos. Los no encontrados son None.

    Raises:
        ValueError: Si la IA no devuelve JSON parseable.
    """
    global _session_cost_usd

    if not text or not text.strip():
        logger.warning("Texto vacio recibido, retornando schema vacio")
        return LeadSchema(**(lead_context or {}))

    provider     = get_provider()
    system_p     = EXTRACTION_SYSTEM
    user_p       = build_user_prompt(text)

    logger.info(f"Extrayendo datos con {settings.LLM_PROVIDER.upper()} ({settings.LLM_MODEL})")

    raw_dict = provider.extract(system_p, user_p)

    # Sumar al acumulador de costo de sesion
    _session_cost_usd += provider.get_last_cost_usd()
    logger.debug(f"Costo acumulado sesion: ${_session_cost_usd:.4f}")

    # Verificar alerta de costo
    if _session_cost_usd >= settings.MAX_COST_PER_RUN_USD:
        logger.warning(
            f"ALERTA: Costo de sesion ${_session_cost_usd:.4f} supera "
            f"el limite de ${settings.MAX_COST_PER_RUN_USD}"
        )

    # Combinar con contexto de Fase 1: los datos de Maps rellenan los campos
    # que la IA no pudo extraer del sitio web (sitio_web, url_maps, calificacion,
    # coordenadas, etc. nunca aparecen en el HTML del negocio).
    # Regla: si la IA devolvio null o no incluyo el campo, usar el valor de Maps.
    if lead_context:
        valid_fields = LeadSchema.model_fields
        for campo, valor in lead_context.items():
            if valor is not None and campo in valid_fields:
                if raw_dict.get(campo) is None:
                    raw_dict[campo] = valor

    # Validar con Pydantic — campos invalidos quedan como None
    try:
        lead = LeadSchema(**raw_dict)
    except ValidationError as e:
        logger.warning(f"Validacion parcial del schema: {e}")
        # Construir schema solo con los campos validos
        clean = {k: v for k, v in raw_dict.items() if k in LeadSchema.model_fields}
        lead  = LeadSchema(**clean)

    logger.info(
        f"Extraccion OK | "
        f"email={lead.email_general or lead.email_personal} | "
        f"dueno={lead.nombre_dueno} | "
        f"costo=${provider.get_last_cost_usd():.5f}"
    )

    return lead


# ── Utilidades de sesion ──────────────────────────────────────────────────────

def get_session_cost() -> float:
    """Retorna el costo total acumulado en la sesion actual (USD)."""
    return _session_cost_usd


def reset_session_cost() -> None:
    """Resetea el acumulador de costo (usar al inicio de cada run)."""
    global _session_cost_usd
    _session_cost_usd = 0.0
