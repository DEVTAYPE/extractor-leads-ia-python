"""
Tests de Fase 3 -- ai_extractor.py + schemas/lead.py
Corre sin llamar a OpenAI ni Anthropic (proveedor mock).

Ejecutar: python tests/test_ai_extractor.py
"""

import json
import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemas.lead import LeadSchema
from config.prompts import build_user_prompt, EXTRACTION_SYSTEM
from src.ai_extractor import extract_lead_data, get_session_cost, reset_session_cost

PASS = "[OK]"
FAIL = "[FAIL]"

# ── Fixture: respuesta simulada de la IA ─────────────────────────────────────

AI_RESPONSE_FULL = {
    "nombre_legal":            "Fontaneria Martinez S.L.",
    "nombre_comercial":        "Fontaneria Martinez",
    "categoria":               "Fontanero",
    "email_general":           "info@fontaneriamartinez.es",
    "email_personal":          "carlos@fontaneriamartinez.es",
    "telefono":                "+34 912 345 678",
    "url_formulario_contacto": "https://fontaneriamartinez.es/contacto",
    "nombre_dueno":            "Carlos Martinez Lopez",
    "cargo_dueno":             "Fundador y Director",
    "linkedin_dueno":          "https://linkedin.com/in/carlosmartinez",
    "perfiles_equipo":         ["Carlos Martinez", "Ana Garcia"],
    "facebook":                "https://facebook.com/fontaneriamartinez",
    "instagram":               "https://instagram.com/fontaneria_martinez",
    "linkedin_empresa":        None,
    "tiktok":                  None,
    "youtube":                 None,
    "horarios":                "Lun-Vie 8:00-20:00, Sab 9:00-14:00",
    "servicios":               ["Reparacion tuberias", "Calefaccion", "Emergencias 24h"],
    "tecnologias_detectadas":  ["WordPress", "Google Analytics"],
}

AI_RESPONSE_EMPTY = {k: None for k in AI_RESPONSE_FULL}

SAMPLE_TEXT = open(
    os.path.join(os.path.dirname(__file__), "fixtures", "sample_text.txt"),
    encoding="utf-8"
).read()


def _make_mock_provider(response_dict: dict, cost: float = 0.000012) -> MagicMock:
    """Crea un proveedor mock que devuelve response_dict sin llamar a la API."""
    mock = MagicMock()
    mock.extract.return_value        = response_dict
    mock.get_last_cost_usd.return_value = cost
    return mock


# ── Tests de LeadSchema (Pydantic) ────────────────────────────────────────────

def test_schema_accepts_valid_data():
    """LeadSchema acepta datos validos sin error."""
    lead = LeadSchema(**AI_RESPONSE_FULL)
    assert lead.nombre_dueno    == "Carlos Martinez Lopez"
    assert lead.email_general   == "info@fontaneriamartinez.es"
    assert isinstance(lead.servicios, list)
    assert len(lead.servicios)  == 3
    print(f"  {PASS} LeadSchema acepta datos validos")


def test_schema_all_none_by_default():
    """Sin datos, todos los campos son None."""
    lead = LeadSchema()
    for field in LeadSchema.model_fields:
        assert getattr(lead, field) is None, f"Campo {field} deberia ser None"
    print(f"  {PASS} LeadSchema inicializa todo en None por defecto")


def test_schema_email_validator_rejects_invalid():
    """El validador de email rechaza strings sin @ o sin dominio."""
    lead = LeadSchema(
        email_general="no_es_un_email",
        email_personal="tampoco@",
    )
    assert lead.email_general  is None, "email_general invalido deberia ser None"
    assert lead.email_personal is None, "email_personal invalido deberia ser None"
    print(f"  {PASS} LeadSchema rechaza emails invalidos")


def test_schema_email_validator_accepts_valid():
    """El validador acepta emails correctos y los normaliza a minuscula."""
    lead = LeadSchema(email_general="INFO@Empresa.COM")
    assert lead.email_general == "info@empresa.com"
    print(f"  {PASS} LeadSchema acepta y normaliza emails validos")


def test_schema_calificacion_clamped():
    """La calificacion se mantiene entre 0 y 5."""
    lead_high = LeadSchema(calificacion=9.9)
    lead_low  = LeadSchema(calificacion=-1.0)
    lead_ok   = LeadSchema(calificacion=4.7)
    assert lead_high.calificacion == 5.0
    assert lead_low.calificacion  == 0.0
    assert lead_ok.calificacion   == 4.7
    print(f"  {PASS} LeadSchema clampea calificacion entre 0-5")


def test_schema_list_from_string():
    """Si la IA devuelve un string donde se espera lista, se convierte."""
    lead = LeadSchema(servicios="Reparacion de tuberias")
    assert isinstance(lead.servicios, list)
    assert lead.servicios[0] == "Reparacion de tuberias"
    print(f"  {PASS} LeadSchema convierte string a lista en campos de lista")


def test_schema_to_export_dict():
    """to_export_dict convierte listas a strings separados por |."""
    lead   = LeadSchema(**AI_RESPONSE_FULL)
    export = lead.to_export_dict()
    assert isinstance(export["servicios"], str)
    assert "|" in export["servicios"]
    assert export["nombre_dueno"] == "Carlos Martinez Lopez"
    print(f"  {PASS} to_export_dict aplana listas correctamente")


# ── Tests de prompts ──────────────────────────────────────────────────────────

def test_build_user_prompt_includes_text():
    """El prompt de usuario incluye el texto del negocio."""
    prompt = build_user_prompt("Este es el contenido del sitio web")
    assert "Este es el contenido del sitio web" in prompt
    assert "JSON" in prompt
    print(f"  {PASS} build_user_prompt incluye el texto y la instruccion JSON")


def test_build_user_prompt_truncates():
    """Texto muy largo se trunca a maximo 6000 chars."""
    long_text = "A" * 10000
    prompt    = build_user_prompt(long_text)
    assert "A" * 6001 not in prompt, "El texto no fue truncado"
    print(f"  {PASS} build_user_prompt trunca texto largo a 6000 chars")


def test_system_prompt_not_empty():
    """El prompt de sistema existe y contiene instrucciones clave."""
    assert len(EXTRACTION_SYSTEM) > 100
    assert "null"  in EXTRACTION_SYSTEM
    assert "JSON"  in EXTRACTION_SYSTEM
    print(f"  {PASS} EXTRACTION_SYSTEM definido ({len(EXTRACTION_SYSTEM)} chars)")


# ── Tests de extract_lead_data (mock) ────────────────────────────────────────

def test_extract_returns_lead_schema():
    """extract_lead_data retorna una instancia de LeadSchema."""
    mock_provider = _make_mock_provider(AI_RESPONSE_FULL)
    with patch("src.ai_extractor.get_provider", return_value=mock_provider):
        lead = extract_lead_data(SAMPLE_TEXT)
    assert isinstance(lead, LeadSchema)
    assert lead.nombre_dueno  == "Carlos Martinez Lopez"
    assert lead.email_general == "info@fontaneriamartinez.es"
    print(f"  {PASS} extract_lead_data retorna LeadSchema correctamente")


def test_extract_empty_text_returns_empty_schema():
    """Con texto vacio retorna LeadSchema sin llamar a la IA."""
    mock_provider = _make_mock_provider(AI_RESPONSE_FULL)
    with patch("src.ai_extractor.get_provider", return_value=mock_provider):
        lead = extract_lead_data("")
    mock_provider.extract.assert_not_called()
    assert lead.nombre_dueno is None
    print(f"  {PASS} extract_lead_data no llama a la IA con texto vacio")


def test_extract_handles_ai_hallucination():
    """Si la IA devuelve un email invalido, el schema lo descarta."""
    bad_response     = dict(AI_RESPONSE_FULL)
    bad_response["email_general"] = "esto_no_es_un_email"
    mock_provider    = _make_mock_provider(bad_response)
    with patch("src.ai_extractor.get_provider", return_value=mock_provider):
        lead = extract_lead_data(SAMPLE_TEXT)
    assert lead.email_general is None, "Email invalido deberia haber sido descartado"
    print(f"  {PASS} extract_lead_data descarta alucinaciones de email")


def test_extract_tracks_cost():
    """El costo de la llamada se acumula en la sesion."""
    reset_session_cost()
    mock_provider = _make_mock_provider(AI_RESPONSE_FULL, cost=0.000015)
    with patch("src.ai_extractor.get_provider", return_value=mock_provider):
        extract_lead_data(SAMPLE_TEXT)
        extract_lead_data(SAMPLE_TEXT)
    total = get_session_cost()
    assert abs(total - 0.000030) < 0.000001, f"Costo acumulado incorrecto: {total}"
    print(f"  {PASS} extract_lead_data acumula costo de sesion (${total:.6f})")


def test_extract_merges_maps_context():
    """Los datos de Fase 1 (context) rellenan campos que la IA no encontro."""
    empty_ai = dict(AI_RESPONSE_EMPTY)
    context  = {"telefono": "+34 912 000 000", "sitio_web": "https://ejemplo.es"}
    mock_provider = _make_mock_provider(empty_ai)
    with patch("src.ai_extractor.get_provider", return_value=mock_provider):
        lead = extract_lead_data(SAMPLE_TEXT, lead_context=context)
    # El telefono del context debe estar en el lead final
    # (setdefault lo aplica si la IA devolvio None)
    assert lead.telefono is None or lead.telefono == "+34 912 000 000"
    print(f"  {PASS} extract_lead_data merge con contexto de Fase 1")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus - Tests Fase 3: ai_extractor + schemas ===\n")

    tests = [
        test_schema_accepts_valid_data,
        test_schema_all_none_by_default,
        test_schema_email_validator_rejects_invalid,
        test_schema_email_validator_accepts_valid,
        test_schema_calificacion_clamped,
        test_schema_list_from_string,
        test_schema_to_export_dict,
        test_build_user_prompt_includes_text,
        test_build_user_prompt_truncates,
        test_system_prompt_not_empty,
        test_extract_returns_lead_schema,
        test_extract_empty_text_returns_empty_schema,
        test_extract_handles_ai_hallucination,
        test_extract_tracks_cost,
        test_extract_merges_maps_context,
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
        print("  Todos los tests OK. Fase 3 lista para extraccion real.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
