"""
Tests de Fase 4 -- enricher.py
Corre sin hacer peticiones reales a DuckDuckGo ni a la IA (mocks).

Ejecutar: python tests/test_enricher.py
"""

import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemas.lead import LeadSchema
from src.enricher import (
    build_search_query,
    snippets_to_text,
    enrich_lead,
    search_duckduckgo,
)
from config.prompts import build_enrichment_prompt, ENRICHMENT_SYSTEM

PASS = "[OK]"
FAIL = "[FAIL]"

# ── Fixtures ──────────────────────────────────────────────────────────────────

DDG_RESULTS = [
    {
        "title": "Fontaneria Martinez - Contacto",
        "body":  "Contacte con Carlos Martinez, fundador de Fontaneria Martinez. Email: carlos@fontaneriamartinez.es",
        "href":  "https://fontaneriamartinez.es/contacto",
    },
    {
        "title": "Fontaneria Martinez en Madrid - Directorio",
        "body":  "Carlos Martinez Lopez, propietario. Tel: +34 912 345 678",
        "href":  "https://directorio-madrid.es/fontaneriamartinez",
    },
]

LEAD_MISSING_EMAIL_AND_OWNER = LeadSchema(
    nombre_comercial = "Fontaneria Martinez",
    ciudad           = "Madrid",
    telefono         = "+34 912 345 678",
    # email_general, email_personal, nombre_dueno -> null
)

LEAD_FULLY_ENRICHED = LeadSchema(
    nombre_comercial = "Fontaneria Martinez",
    ciudad           = "Madrid",
    email_general    = "info@fontaneriamartinez.es",
    nombre_dueno     = "Carlos Martinez",
)


# ── Tests de build_search_query ───────────────────────────────────────────────

def test_query_email_general():
    q = build_search_query("Fontaneria Martinez", "Madrid", "email_general")
    assert "Fontaneria Martinez" in q
    assert "Madrid" in q
    assert "email" in q.lower() or "contacto" in q.lower()
    print(f"  {PASS} build_search_query email_general: '{q}'")


def test_query_nombre_dueno():
    q = build_search_query("Clinica Lopez", "Barcelona", "nombre_dueno")
    assert "Clinica Lopez" in q
    assert any(w in q.lower() for w in ["dueno", "fundador", "director", "propietario"])
    print(f"  {PASS} build_search_query nombre_dueno incluye terminos de busqueda de dueno")


def test_query_wraps_name_in_quotes():
    """El nombre del negocio va entre comillas para busqueda exacta."""
    q = build_search_query("Clinica Dental Lopez", "Madrid", "email_general")
    assert '"Clinica Dental Lopez"' in q
    print(f"  {PASS} build_search_query envuelve nombre en comillas")


# ── Tests de snippets_to_text ────────────────────────────────────────────────

def test_snippets_to_text_includes_all_results():
    text = snippets_to_text(DDG_RESULTS)
    assert "Carlos Martinez" in text
    assert "carlos@fontaneriamartinez.es" in text
    assert "Directorio" in text
    print(f"  {PASS} snippets_to_text incluye todos los resultados ({len(text)} chars)")


def test_snippets_to_text_empty():
    text = snippets_to_text([])
    assert text == ""
    print(f"  {PASS} snippets_to_text retorna '' para lista vacia")


# ── Tests de build_enrichment_prompt ────────────────────────────────────────

def test_enrichment_prompt_includes_field_label():
    prompt = build_enrichment_prompt("Texto de snippets", "email de contacto")
    assert "email de contacto" in prompt
    assert "Texto de snippets" in prompt
    assert "valor" in prompt
    print(f"  {PASS} build_enrichment_prompt incluye field_label y snippets")


def test_enrichment_prompt_truncates_snippets():
    long_snippet = "X" * 5000
    prompt       = build_enrichment_prompt(long_snippet, "email")
    assert "X" * 3001 not in prompt
    print(f"  {PASS} build_enrichment_prompt trunca snippets a 3000 chars")


def test_enrichment_system_prompt_exists():
    assert len(ENRICHMENT_SYSTEM) > 50
    assert "null"  in ENRICHMENT_SYSTEM
    print(f"  {PASS} ENRICHMENT_SYSTEM definido ({len(ENRICHMENT_SYSTEM)} chars)")


# ── Tests de enrich_lead (mock DuckDuckGo + mock IA) ─────────────────────────

def _mock_provider_returning(valor):
    """Proveedor mock que siempre devuelve {'valor': valor}."""
    mock = MagicMock()
    mock.extract.return_value           = {"valor": valor}
    mock.get_last_cost_usd.return_value = 0.000005
    return mock


def test_enrich_fills_null_email():
    """El enriquecedor rellena email_general cuando la IA lo encuentra."""
    mock_provider = _mock_provider_returning("carlos@fontaneriamartinez.es")

    with patch("src.enricher.search_duckduckgo", return_value=DDG_RESULTS), \
         patch("src.enricher.get_provider", return_value=mock_provider):
        enriched = enrich_lead(LEAD_MISSING_EMAIL_AND_OWNER, "Fontaneria Martinez", "Madrid")

    assert enriched.email_general == "carlos@fontaneriamartinez.es"
    print(f"  {PASS} enrich_lead rellena email_general con el valor encontrado")


def test_enrich_fills_nombre_dueno():
    """El enriquecedor rellena nombre_dueno cuando la IA lo encuentra."""
    # Lead con email ya relleno pero sin dueno -> la primera busqueda va a nombre_dueno
    lead_sin_dueno = LeadSchema(
        nombre_comercial = "Fontaneria Martinez",
        ciudad           = "Madrid",
        email_general    = "info@fontaneriamartinez.es",  # ya tiene email
        # nombre_dueno, email_personal -> null
    )

    mock_provider = _mock_provider_returning("Carlos Martinez Lopez")

    with patch("src.enricher.search_duckduckgo", return_value=DDG_RESULTS), \
         patch("src.enricher.get_provider", return_value=mock_provider):
        enriched = enrich_lead(lead_sin_dueno, "Fontaneria Martinez", "Madrid", max_searches=2)

    assert enriched.nombre_dueno == "Carlos Martinez Lopez"
    print(f"  {PASS} enrich_lead rellena nombre_dueno cuando email ya existe")


def test_enrich_skips_already_filled_fields():
    """No busca campos que ya tienen valor."""
    with patch("src.enricher.search_duckduckgo", return_value=DDG_RESULTS) as mock_ddg, \
         patch("src.enricher.get_provider", return_value=_mock_provider_returning("algo")):
        enrich_lead(LEAD_FULLY_ENRICHED, "Fontaneria Martinez", "Madrid")

    # email_general y nombre_dueno ya tienen valor -> 0 busquedas para esos campos
    # Solo buscaria email_personal, cargo_dueno, linkedin_dueno (los que faltan)
    # Pero el limite es 2, asi que max 2 llamadas
    assert mock_ddg.call_count <= 2
    print(f"  {PASS} enrich_lead omite campos ya rellenos ({mock_ddg.call_count} busquedas)")


def test_enrich_respects_max_searches():
    """Nunca hace mas busquedas que max_searches."""
    with patch("src.enricher.search_duckduckgo", return_value=DDG_RESULTS) as mock_ddg, \
         patch("src.enricher.get_provider", return_value=_mock_provider_returning(None)):
        enrich_lead(LEAD_MISSING_EMAIL_AND_OWNER, "Fontaneria Martinez", "Madrid", max_searches=1)

    assert mock_ddg.call_count <= 1, f"Hizo {mock_ddg.call_count} busquedas, maximo era 1"
    print(f"  {PASS} enrich_lead respeta max_searches=1")


def test_enrich_handles_empty_ddg_results():
    """Si DuckDuckGo no devuelve resultados, no llama a la IA y continua."""
    mock_provider = _mock_provider_returning("algo")

    with patch("src.enricher.search_duckduckgo", return_value=[]), \
         patch("src.enricher.get_provider", return_value=mock_provider):
        enriched = enrich_lead(LEAD_MISSING_EMAIL_AND_OWNER, "Fontaneria Martinez", "Madrid")

    mock_provider.extract.assert_not_called()
    assert enriched.email_general is None
    print(f"  {PASS} enrich_lead no llama a la IA si DuckDuckGo no devuelve resultados")


def test_enrich_handles_ai_returning_null():
    """Si la IA devuelve null para el campo, no modifica el lead."""
    with patch("src.enricher.search_duckduckgo", return_value=DDG_RESULTS), \
         patch("src.enricher.get_provider", return_value=_mock_provider_returning(None)):
        enriched = enrich_lead(LEAD_MISSING_EMAIL_AND_OWNER, "Fontaneria Martinez", "Madrid")

    assert enriched.email_general is None
    print(f"  {PASS} enrich_lead no modifica el lead si la IA devuelve null")


def test_enrich_handles_empty_nombre():
    """Si no se pasa nombre del negocio, retorna el lead sin cambios."""
    with patch("src.enricher.search_duckduckgo") as mock_ddg:
        enriched = enrich_lead(LEAD_MISSING_EMAIL_AND_OWNER, nombre="", ciudad="Madrid")

    mock_ddg.assert_not_called()
    assert enriched.email_general is None
    print(f"  {PASS} enrich_lead retorna lead sin cambios si nombre esta vacio")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus - Tests Fase 4: enricher ===\n")

    tests = [
        test_query_email_general,
        test_query_nombre_dueno,
        test_query_wraps_name_in_quotes,
        test_snippets_to_text_includes_all_results,
        test_snippets_to_text_empty,
        test_enrichment_prompt_includes_field_label,
        test_enrichment_prompt_truncates_snippets,
        test_enrichment_system_prompt_exists,
        test_enrich_fills_null_email,
        test_enrich_fills_nombre_dueno,
        test_enrich_skips_already_filled_fields,
        test_enrich_respects_max_searches,
        test_enrich_handles_empty_ddg_results,
        test_enrich_handles_ai_returning_null,
        test_enrich_handles_empty_nombre,
    ]

    failed = []
    for t in tests:
        try:
            t()
        except Exception as e:
            print(f"  {FAIL} {t.__name__} - {e}")
            failed.append(t.__name__)

    print(f"\n---------------------------------------------")
    if not failed:
        print("  Todos los tests OK. Fase 4 lista para enriquecimiento real.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
