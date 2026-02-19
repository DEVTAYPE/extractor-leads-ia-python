"""
Fase 5 -- Scoring de Leads (Premium)

Calcula un puntaje 1-100 para cada lead en base a la cantidad y calidad
de datos que se pudieron recopilar. Mas datos = lead mas accionable.

Logica de puntaje:
    Cada campo tiene un peso segun su valor comercial para el outreach.
    El score final es la suma de los pesos obtenidos, normalizado a 100.

Uso:
    from src.lead_scorer import score_lead
    score = score_lead(lead)   # int entre 1 y 100
"""

import logging

from schemas.lead import LeadSchema

logger = logging.getLogger(__name__)

# ── Tabla de pesos ─────────────────────────────────────────────────────────────
# Cada entrada: (campo_del_schema, puntos)
# Total maximo posible = suma de todos los puntos = 100

_FIELD_WEIGHTS: list[tuple[str, int]] = [
    # Contacto directo (max 35 pts)
    ("email_general",           15),
    ("email_personal",          12),
    ("telefono",                 8),

    # Personas clave (max 20 pts)
    ("nombre_dueno",            10),
    ("cargo_dueno",              5),
    ("linkedin_dueno",           5),

    # Identidad del negocio (max 15 pts)
    ("nombre_comercial",         5),
    ("categoria",                5),
    ("servicios",                5),

    # Presencia web y social (max 15 pts)
    ("sitio_web",                5),
    ("facebook",                 3),
    ("instagram",                3),
    ("linkedin_empresa",         4),

    # Operacion y contexto (max 10 pts)
    ("horarios",                 4),
    ("calificacion",             3),
    ("num_resenas",              3),

    # Bonus: datos premium ya calculados (max 5 pts)
    ("email_status",             3),   # si fue verificado
    ("linkedin_dueno",           2),   # ya contado arriba, ignorado en suma
]

# Versión sin duplicados para el calculo real
_WEIGHTS: list[tuple[str, int]] = [
    ("email_general",    15),
    ("email_personal",   12),
    ("telefono",          8),
    ("nombre_dueno",     10),
    ("cargo_dueno",       5),
    ("linkedin_dueno",    7),
    ("nombre_comercial",  5),
    ("categoria",         5),
    ("servicios",         5),
    ("sitio_web",         5),
    ("facebook",          3),
    ("instagram",         3),
    ("linkedin_empresa",  4),
    ("horarios",          4),
    ("calificacion",      3),
    ("num_resenas",       3),
    ("email_status",      3),
]

_MAX_SCORE: int = sum(w for _, w in _WEIGHTS)   # 100


# ── Funcion publica ───────────────────────────────────────────────────────────

def score_lead(lead: LeadSchema) -> int:
    """
    Calcula el lead score (1-100) en base a los campos presentes en el schema.

    Reglas:
    - Campos None = 0 puntos.
    - email_status suma puntos solo si el valor es "verified" (no "invalid").
    - El resultado se normaliza a la escala 1-100 (minimo siempre 1).

    Args:
        lead: LeadSchema con los datos del negocio.

    Returns:
        Entero entre 1 y 100.
    """
    lead_dict = lead.model_dump()
    raw_score = 0

    for field, points in _WEIGHTS:
        value = lead_dict.get(field)

        # email_status solo suma si esta verificado
        if field == "email_status":
            if value == "verified":
                raw_score += points
            continue

        # Cualquier otro campo: suma si no es None ni lista vacia
        if value is not None:
            if isinstance(value, list) and len(value) == 0:
                continue
            raw_score += points

    # Normalizar a 1-100
    score = max(1, round((raw_score / _MAX_SCORE) * 100))

    logger.debug(
        f"score_lead: raw={raw_score}/{_MAX_SCORE} -> score={score} "
        f"| email={bool(lead.email_general or lead.email_personal)} "
        f"| dueno={bool(lead.nombre_dueno)}"
    )

    return score
