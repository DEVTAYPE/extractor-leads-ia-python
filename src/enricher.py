"""
Fase 4 -- Enriquecimiento Externo en Cascada

Para los campos criticos que quedaron null despues de Fase 3,
realiza busquedas secundarias en DuckDuckGo y re-extrae el dato puntual con IA.

Uso:
    from src.enricher import enrich_lead
    lead = enrich_lead(lead, nombre="Clinica Lopez", ciudad="Madrid")
"""

import json
import logging

from duckduckgo_search import DDGS

from config.prompts import ENRICHMENT_SYSTEM, build_enrichment_prompt
from schemas.lead import LeadSchema
from src.ai_extractor import get_provider

logger = logging.getLogger(__name__)

# ── Configuracion ─────────────────────────────────────────────────────────────

# Maximo de busquedas externas por lead (controla costos)
MAX_SEARCHES_PER_LEAD = 2

# Campos a enriquecer, en orden de prioridad, con su query label para la IA
_ENRICHABLE_FIELDS: list[tuple[str, str]] = [
    ("email_general",  "email de contacto del negocio"),
    ("email_personal", "email personal del dueno o director"),
    ("nombre_dueno",   "nombre del dueno, fundador o director del negocio"),
    ("cargo_dueno",    "cargo del dueno o director del negocio"),
    ("linkedin_dueno", "perfil de LinkedIn del dueno"),
]


# ── Busqueda DuckDuckGo ───────────────────────────────────────────────────────

def search_duckduckgo(query: str, max_results: int = 3) -> list[dict]:
    """
    Realiza una busqueda en DuckDuckGo y retorna los primeros N resultados.

    Cada resultado es un dict con: 'title', 'href', 'body' (snippet).
    Retorna lista vacia si la busqueda falla.
    """
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        logger.debug(f"DuckDuckGo '{query}': {len(results)} resultados")
        return results
    except Exception as e:
        logger.warning(f"DuckDuckGo error para '{query}': {e}")
        return []


def build_search_query(nombre: str, ciudad: str, field: str) -> str:
    """
    Construye la query de busqueda para un campo especifico.

    Ejemplos:
        email_general  -> '"Clinica Lopez" Madrid email contacto'
        nombre_dueno   -> '"Clinica Lopez" Madrid dueno OR propietario OR fundador OR director'
        linkedin_dueno -> '"Clinica Lopez" Madrid LinkedIn director'
    """
    base = f'"{nombre}" {ciudad}'

    queries = {
        "email_general":  f"{base} email contacto",
        "email_personal": f"{base} email director dueno",
        "nombre_dueno":   f"{base} dueno OR propietario OR fundador OR director",
        "cargo_dueno":    f"{base} director gerente equipo directivo",
        "linkedin_dueno": f"{base} LinkedIn director fundador",
    }
    return queries.get(field, f"{base} {field}")


def snippets_to_text(results: list[dict]) -> str:
    """Convierte los resultados de DuckDuckGo a texto concatenado para la IA."""
    parts = []
    for r in results:
        title = r.get("title", "")
        body  = r.get("body", "")
        href  = r.get("href", "")
        parts.append(f"[{title}]\n{body}\nFuente: {href}")
    return "\n\n".join(parts)


# ── Extraccion puntual con IA ─────────────────────────────────────────────────

def _extract_single_field(snippets_text: str, field_label: str) -> str | None:
    """
    Usa la IA para extraer un campo especifico desde snippets de busqueda.
    Retorna el valor como string, o None si no se encontro.
    """
    provider   = get_provider()
    system_p   = ENRICHMENT_SYSTEM
    user_p     = build_enrichment_prompt(snippets_text, field_label)

    try:
        raw = provider.extract(system_p, user_p)
        valor = raw.get("valor")
        cost  = provider.get_last_cost_usd()
        logger.debug(f"Enriquecimiento IA | campo='{field_label}' | valor={valor} | costo=${cost:.6f}")
        return valor if valor and str(valor).strip() else None
    except (ValueError, KeyError) as e:
        logger.warning(f"Error en extraccion de enrichment para '{field_label}': {e}")
        return None


# ── Funcion principal ─────────────────────────────────────────────────────────

def enrich_lead(
    lead: LeadSchema,
    nombre: str,
    ciudad: str,
    max_searches: int = MAX_SEARCHES_PER_LEAD,
) -> LeadSchema:
    """
    Enriquece un LeadSchema buscando en DuckDuckGo los campos que quedaron null.

    Solo actua sobre _ENRICHABLE_FIELDS y solo si el campo es null.
    Se detiene cuando alcanza max_searches (control de costo).

    Args:
        lead:         LeadSchema de Fase 3 (puede tener campos null).
        nombre:       Nombre del negocio (para construir la query).
        ciudad:       Ciudad del negocio (para acotar la busqueda).
        max_searches: Maximo de busquedas externas permitidas para este lead.

    Returns:
        LeadSchema actualizado con los campos que se pudieron enriquecer.
    """
    if not nombre:
        logger.warning("Nombre del negocio vacio, no se puede enriquecer")
        return lead

    searches_done = 0
    lead_dict     = lead.model_dump()

    logger.info(f"Iniciando enriquecimiento para '{nombre}' en '{ciudad}'")

    for field, field_label in _ENRICHABLE_FIELDS:
        if searches_done >= max_searches:
            logger.info(f"Limite de busquedas alcanzado ({max_searches}), deteniendo")
            break

        current_value = lead_dict.get(field)
        if current_value is not None:
            logger.debug(f"Campo '{field}' ya tiene valor, omitiendo")
            continue

        # Construir query y buscar en DuckDuckGo
        query   = build_search_query(nombre, ciudad, field)
        results = search_duckduckgo(query, max_results=3)
        searches_done += 1

        if not results:
            logger.debug(f"Sin resultados para '{field}' en DuckDuckGo")
            continue

        # Extraer el campo puntual con IA
        snippets_text = snippets_to_text(results)
        valor         = _extract_single_field(snippets_text, field_label)

        if valor:
            lead_dict[field] = valor
            logger.info(f"Enriquecido '{field}': {valor}")
            print(f"  [Enriched] {field}: {valor}")
        else:
            logger.debug(f"No se encontro '{field}' en los snippets")

    # Reconstruir el LeadSchema con fields actualizados
    # (Pydantic revalida los campos enriquecidos)
    enriched_lead = LeadSchema(**lead_dict)

    logger.info(
        f"Enriquecimiento completado | "
        f"busquedas={searches_done} | "
        f"email={enriched_lead.email_general or enriched_lead.email_personal} | "
        f"dueno={enriched_lead.nombre_dueno}"
    )
    return enriched_lead
