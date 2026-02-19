"""
Fase 5 -- Generador de Icebreakers (Premium)

Usa la IA para generar la primera linea personalizada de un email de prospeccion
fria, basada en los datos del lead: servicios, calificacion, dueno, etc.

La respuesta es texto puro (no JSON) — una sola frase impactante y especifica.

Uso:
    from src.icebreaker import generate_icebreaker
    line = generate_icebreaker(lead)
    # -> "Vi que Clinica Lopez lleva mas de 200 resenas con 4.9 estrellas en Madrid..."
"""

import logging

from config.prompts import ICEBREAKER_SYSTEM, build_icebreaker_prompt
from schemas.lead import LeadSchema
from src.ai_extractor import get_provider

logger = logging.getLogger(__name__)


# ── Funcion publica ───────────────────────────────────────────────────────────

def generate_icebreaker(lead: LeadSchema) -> str | None:
    """
    Genera una primera linea de email personalizada para el lead.

    Construye un contexto con los datos disponibles y pide al modelo
    que escriba UNA frase especifica y no generica.

    Args:
        lead: LeadSchema con los datos del negocio.

    Returns:
        String con el icebreaker, o None si no se pudo generar.
    """
    nombre = lead.nombre_comercial or lead.nombre_legal
    if not nombre:
        logger.warning("generate_icebreaker: lead sin nombre, omitiendo")
        return None

    # Preparar contexto
    servicios_str = ""
    if lead.servicios:
        servicios_str = ", ".join(lead.servicios[:5])   # max 5 servicios

    calificacion_str = str(lead.calificacion) if lead.calificacion else ""
    num_resenas_str  = str(lead.num_resenas)  if lead.num_resenas  else ""

    # Detalle adicional: tecnologias si hay, o url del sitio
    detalle = ""
    if lead.tecnologias_detectadas:
        detalle = f"Usa: {', '.join(lead.tecnologias_detectadas[:3])}"
    elif lead.sitio_web:
        detalle = f"Sitio web: {lead.sitio_web}"

    user_prompt = build_icebreaker_prompt(
        nombre       = nombre,
        categoria    = lead.categoria    or "",
        ciudad       = lead.ciudad       or "",
        servicios    = servicios_str,
        nombre_dueno = lead.nombre_dueno or "",
        calificacion = calificacion_str,
        num_resenas  = num_resenas_str,
        detalle      = detalle,
    )

    try:
        provider = get_provider()

        # El icebreaker es texto libre, no JSON.
        # Aprovechamos el mismo metodo extract() pero con un system prompt
        # que indica respuesta de texto plano; la clave "valor" no aplica aqui.
        # Usamos un wrapper que pide el texto sin JSON.
        raw = _call_provider_for_text(provider, user_prompt)

        if not raw or not raw.strip():
            logger.warning("generate_icebreaker: respuesta vacia del modelo")
            return None

        # Limpiar comillas externas si el modelo las incluyo
        icebreaker = raw.strip().strip('"').strip("'")

        cost = provider.get_last_cost_usd()
        logger.info(
            f"generate_icebreaker: OK | negocio='{nombre}' | "
            f"chars={len(icebreaker)} | costo=${cost:.6f}"
        )
        return icebreaker

    except Exception as e:
        logger.warning(f"generate_icebreaker: error para '{nombre}': {e}")
        return None


def _call_provider_for_text(provider, user_prompt: str) -> str:
    """
    Llama al proveedor LLM esperando respuesta de texto libre (no JSON).

    Envuelve el resultado en un dict {"valor": <texto>} para reutilizar
    el metodo extract() del proveedor sin modificar su interfaz.
    """
    # Usamos un system prompt que pide texto puro, no JSON.
    # Como el proveedor espera JSON, hacemos que la respuesta sea
    # {"valor": "<el icebreaker aqui>"} y extraemos el campo.
    json_wrapper_system = (
        ICEBREAKER_SYSTEM
        + '\n\nIMPORTANTE FORMATO: devuelve tu respuesta como JSON: {"valor": "<icebreaker aqui>"}'
    )

    raw_dict = provider.extract(json_wrapper_system, user_prompt)
    return str(raw_dict.get("valor", "") or "")
