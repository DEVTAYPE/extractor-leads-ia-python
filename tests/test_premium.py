"""
Tests de Fase 5 -- email_validator, lead_scorer, icebreaker
Corre sin hacer peticiones reales a DNS, SMTP ni a la IA (mocks).

Ejecutar: python tests/test_premium.py
"""

import sys
import os
from unittest.mock import MagicMock, patch, PropertyMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemas.lead import LeadSchema
from src.email_validator import verify_email, _get_mx_host, _smtp_probe
from src.lead_scorer import score_lead, _WEIGHTS, _MAX_SCORE
from src.icebreaker import generate_icebreaker
from config.prompts import build_icebreaker_prompt, ICEBREAKER_SYSTEM

PASS = "[OK]"
FAIL = "[FAIL]"


# ── Fixtures ──────────────────────────────────────────────────────────────────

LEAD_FULL = LeadSchema(
    nombre_comercial  = "Clinica Lopez",
    categoria         = "Clinica Dental",
    ciudad            = "Barcelona",
    email_general     = "info@clinicalopez.es",
    email_personal    = "lopez@clinicalopez.es",
    telefono          = "+34 932 000 000",
    nombre_dueno      = "Dr. Antonio Lopez",
    cargo_dueno       = "Director Medico",
    linkedin_dueno    = "https://linkedin.com/in/antoniolopez",
    servicios         = ["Ortodoncia", "Implantes", "Blanqueamiento"],
    calificacion      = 4.8,
    num_resenas       = 312,
    sitio_web         = "https://clinicalopez.es",
    facebook          = "https://facebook.com/clinicalopez",
    instagram         = "https://instagram.com/clinicalopez",
    horarios          = "Lun-Vie 9:00-20:00",
    email_status      = "verified",
)

LEAD_MINIMAL = LeadSchema(
    nombre_comercial = "Bar Pepe",
)

LEAD_ONLY_EMAIL = LeadSchema(
    nombre_comercial = "Fontaneria Gomez",
    email_general    = "gomez@fontaneriagomez.es",
)


# ── Tests de email_validator ──────────────────────────────────────────────────

def test_verify_email_invalid_format():
    """Emails sin @ retornan 'invalid' sin hacer consultas DNS."""
    with patch("src.email_validator._get_mx_host") as mock_mx:
        result = verify_email("esto_no_es_un_email")
    mock_mx.assert_not_called()
    assert result == "invalid"
    print(f"  {PASS} verify_email: formato invalido -> 'invalid'")


def test_verify_email_empty_string():
    """Email vacio retorna 'invalid'."""
    assert verify_email("") == "invalid"
    assert verify_email(None) == "invalid"
    print(f"  {PASS} verify_email: email vacio/None -> 'invalid'")


def test_verify_email_no_mx_record():
    """Sin registros MX el email es 'invalid'."""
    with patch("src.email_validator._get_mx_host", return_value=None):
        result = verify_email("carlos@dominiosinmx.example")
    assert result == "invalid"
    print(f"  {PASS} verify_email: sin MX -> 'invalid'")


def test_verify_email_smtp_accepts():
    """Si el SMTP devuelve 250, el email es 'verified'."""
    with patch("src.email_validator._get_mx_host", return_value="mail.example.es"), \
         patch("src.email_validator._smtp_probe", return_value="verified"):
        result = verify_email("carlos@example.es")
    assert result == "verified"
    print(f"  {PASS} verify_email: SMTP 250 -> 'verified'")


def test_verify_email_smtp_rejects():
    """Si el SMTP rechaza (5xx), el email es 'invalid'."""
    with patch("src.email_validator._get_mx_host", return_value="mail.example.es"), \
         patch("src.email_validator._smtp_probe", return_value="invalid"):
        result = verify_email("unknown@example.es")
    assert result == "invalid"
    print(f"  {PASS} verify_email: SMTP 5xx -> 'invalid'")


def test_verify_email_smtp_timeout():
    """Si el SMTP falla por timeout, el email es 'risky'."""
    with patch("src.email_validator._get_mx_host", return_value="mail.example.es"), \
         patch("src.email_validator._smtp_probe", return_value="risky"):
        result = verify_email("carlos@example.es")
    assert result == "risky"
    print(f"  {PASS} verify_email: SMTP timeout -> 'risky'")


def test_get_mx_host_no_dnspython():
    """Si dnspython no esta instalado, _get_mx_host retorna None."""
    import builtins
    real_import = builtins.__import__

    def mock_import(name, *args, **kwargs):
        if name == "dns.resolver":
            raise ImportError("dns not installed")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=mock_import):
        result = _get_mx_host("cualquier-dominio.es")
    assert result is None
    print(f"  {PASS} _get_mx_host: sin dnspython -> None (sin crash)")


def test_smtp_probe_verified():
    """_smtp_probe retorna 'verified' si rcpt responde 250."""
    mock_smtp = MagicMock()
    mock_smtp.__enter__ = MagicMock(return_value=mock_smtp)
    mock_smtp.__exit__  = MagicMock(return_value=False)
    mock_smtp.rcpt.return_value = (250, b"OK")

    with patch("smtplib.SMTP", return_value=mock_smtp):
        result = _smtp_probe("mail.fake.es", "test@fake.es")
    assert result == "verified"
    print(f"  {PASS} _smtp_probe: rcpt 250 -> 'verified'")


def test_smtp_probe_rejected():
    """_smtp_probe retorna 'invalid' si rcpt responde 550."""
    mock_smtp = MagicMock()
    mock_smtp.__enter__ = MagicMock(return_value=mock_smtp)
    mock_smtp.__exit__  = MagicMock(return_value=False)
    mock_smtp.rcpt.return_value = (550, b"User unknown")

    with patch("smtplib.SMTP", return_value=mock_smtp):
        result = _smtp_probe("mail.fake.es", "noexiste@fake.es")
    assert result == "invalid"
    print(f"  {PASS} _smtp_probe: rcpt 550 -> 'invalid'")


# ── Tests de lead_scorer ──────────────────────────────────────────────────────

def test_score_max_table_is_100():
    """La suma de todos los pesos debe ser exactamente 100."""
    assert _MAX_SCORE == 100, f"_MAX_SCORE={_MAX_SCORE}, esperado 100"
    print(f"  {PASS} _MAX_SCORE == 100 (suma de pesos calibrada)")


def test_score_full_lead_is_high():
    """Un lead completo con email_status=verified debe tener score >= 80."""
    score = score_lead(LEAD_FULL)
    assert score >= 80, f"score={score}, esperado >= 80 para lead completo"
    assert 1 <= score <= 100
    print(f"  {PASS} score_lead(LEAD_FULL) = {score} (>= 80)")


def test_score_minimal_lead_is_low():
    """Un lead con solo nombre debe tener score bajo pero >= 1."""
    score = score_lead(LEAD_MINIMAL)
    assert 1 <= score <= 20, f"score={score}, esperado <= 20 para lead minimo"
    print(f"  {PASS} score_lead(LEAD_MINIMAL) = {score} (bajo, >= 1)")


def test_score_empty_lead_minimum_1():
    """Un LeadSchema vacio debe retornar score = 1 (minimo garantizado)."""
    score = score_lead(LeadSchema())
    assert score == 1, f"score={score}, esperado 1 para lead vacio"
    print(f"  {PASS} score_lead(LeadSchema()) = 1 (minimo garantizado)")


def test_score_email_adds_points():
    """Un lead con email tiene mas puntos que sin email."""
    score_sin = score_lead(LEAD_MINIMAL)
    score_con = score_lead(LEAD_ONLY_EMAIL)
    assert score_con > score_sin
    print(f"  {PASS} email aporta puntos: sin={score_sin} < con={score_con}")


def test_score_email_status_verified_adds_points():
    """email_status='verified' agrega puntos; 'invalid' no agrega."""
    lead_verified = LeadSchema(
        nombre_comercial = "Test Biz",
        email_general    = "test@test.es",
        email_status     = "verified",
    )
    lead_invalid = LeadSchema(
        nombre_comercial = "Test Biz",
        email_general    = "test@test.es",
        email_status     = "invalid",
    )
    score_v = score_lead(lead_verified)
    score_i = score_lead(lead_invalid)
    assert score_v > score_i, f"verified={score_v} debe ser > invalid={score_i}"
    print(f"  {PASS} email_status verified({score_v}) > invalid({score_i})")


def test_score_always_in_range():
    """El score siempre esta entre 1 y 100 para cualquier lead."""
    leads = [LeadSchema(), LEAD_MINIMAL, LEAD_ONLY_EMAIL, LEAD_FULL]
    for lead in leads:
        s = score_lead(lead)
        assert 1 <= s <= 100, f"score fuera de rango: {s}"
    print(f"  {PASS} score siempre entre 1-100 para todos los fixtures")


# ── Tests de icebreaker ───────────────────────────────────────────────────────

def _mock_icebreaker_provider(texto: str):
    """Mock del proveedor que retorna el icebreaker envuelto en {'valor': ...}."""
    mock = MagicMock()
    mock.extract.return_value           = {"valor": texto}
    mock.get_last_cost_usd.return_value = 0.000008
    return mock


def test_icebreaker_returns_text():
    """generate_icebreaker retorna el texto del mock."""
    expected = "Vi que Clinica Lopez lidera con 4.8 estrellas en Barcelona por sus implantes dentales."
    mock_provider = _mock_icebreaker_provider(expected)

    with patch("src.icebreaker.get_provider", return_value=mock_provider):
        result = generate_icebreaker(LEAD_FULL)

    assert result == expected
    print(f"  {PASS} generate_icebreaker retorna texto del proveedor")


def test_icebreaker_strips_quotes():
    """generate_icebreaker limpia comillas externas del resultado."""
    texto_con_comillas = '"Primera linea de email aqui."'
    mock_provider = _mock_icebreaker_provider(texto_con_comillas)

    with patch("src.icebreaker.get_provider", return_value=mock_provider):
        result = generate_icebreaker(LEAD_FULL)

    assert not result.startswith('"')
    assert not result.endswith('"')
    print(f"  {PASS} generate_icebreaker elimina comillas externas")


def test_icebreaker_no_nombre_returns_none():
    """Lead sin nombre retorna None sin llamar a la IA."""
    lead_sin_nombre = LeadSchema(ciudad="Madrid")
    mock_provider = _mock_icebreaker_provider("algo")

    with patch("src.icebreaker.get_provider", return_value=mock_provider):
        result = generate_icebreaker(lead_sin_nombre)

    mock_provider.extract.assert_not_called()
    assert result is None
    print(f"  {PASS} generate_icebreaker: lead sin nombre -> None (sin llamada IA)")


def test_icebreaker_empty_response_returns_none():
    """Si la IA devuelve vacio, retorna None."""
    mock_provider = _mock_icebreaker_provider("")

    with patch("src.icebreaker.get_provider", return_value=mock_provider):
        result = generate_icebreaker(LEAD_MINIMAL)

    assert result is None
    print(f"  {PASS} generate_icebreaker: respuesta vacia -> None")


def test_icebreaker_uses_nombre_legal_as_fallback():
    """Si no hay nombre_comercial, usa nombre_legal."""
    lead = LeadSchema(nombre_legal="Empresa S.L.", ciudad="Madrid")
    mock_provider = _mock_icebreaker_provider("Icebreaker con nombre legal")

    with patch("src.icebreaker.get_provider", return_value=mock_provider):
        result = generate_icebreaker(lead)

    assert result is not None
    mock_provider.extract.assert_called_once()
    print(f"  {PASS} generate_icebreaker: usa nombre_legal como fallback")


def test_build_icebreaker_prompt_includes_fields():
    """build_icebreaker_prompt incluye todos los campos clave."""
    prompt = build_icebreaker_prompt(
        nombre       = "Clinica Lopez",
        categoria    = "Clinica Dental",
        ciudad       = "Barcelona",
        servicios    = "Ortodoncia, Implantes",
        nombre_dueno = "Dr. Antonio Lopez",
        calificacion = "4.8",
        num_resenas  = "312",
    )
    assert "Clinica Lopez"    in prompt
    assert "Clinica Dental"   in prompt
    assert "Barcelona"        in prompt
    assert "Ortodoncia"       in prompt
    assert "Dr. Antonio Lopez" in prompt
    assert "4.8"              in prompt
    print(f"  {PASS} build_icebreaker_prompt incluye todos los campos")


def test_build_icebreaker_prompt_defaults_for_missing():
    """Campos vacios se rellenan con placeholders (no crash)."""
    prompt = build_icebreaker_prompt(nombre="Solo Nombre")
    assert "Solo Nombre" in prompt
    assert "No especificada" in prompt
    print(f"  {PASS} build_icebreaker_prompt no falla con campos vacios")


def test_icebreaker_system_prompt_exists():
    """ICEBREAKER_SYSTEM esta definido y tiene reglas."""
    assert len(ICEBREAKER_SYSTEM) > 100
    assert "frase" in ICEBREAKER_SYSTEM.lower() or "LINEA" in ICEBREAKER_SYSTEM
    print(f"  {PASS} ICEBREAKER_SYSTEM definido ({len(ICEBREAKER_SYSTEM)} chars)")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus - Tests Fase 5: Premium Modules ===\n")

    print("-- email_validator --")
    email_tests = [
        test_verify_email_invalid_format,
        test_verify_email_empty_string,
        test_verify_email_no_mx_record,
        test_verify_email_smtp_accepts,
        test_verify_email_smtp_rejects,
        test_verify_email_smtp_timeout,
        test_get_mx_host_no_dnspython,
        test_smtp_probe_verified,
        test_smtp_probe_rejected,
    ]

    print("\n-- lead_scorer --")
    scorer_tests = [
        test_score_max_table_is_100,
        test_score_full_lead_is_high,
        test_score_minimal_lead_is_low,
        test_score_empty_lead_minimum_1,
        test_score_email_adds_points,
        test_score_email_status_verified_adds_points,
        test_score_always_in_range,
    ]

    print("\n-- icebreaker --")
    icebreaker_tests = [
        test_icebreaker_returns_text,
        test_icebreaker_strips_quotes,
        test_icebreaker_no_nombre_returns_none,
        test_icebreaker_empty_response_returns_none,
        test_icebreaker_uses_nombre_legal_as_fallback,
        test_build_icebreaker_prompt_includes_fields,
        test_build_icebreaker_prompt_defaults_for_missing,
        test_icebreaker_system_prompt_exists,
    ]

    all_tests = email_tests + scorer_tests + icebreaker_tests
    failed = []

    for t in all_tests:
        try:
            t()
        except Exception as e:
            print(f"  {FAIL} {t.__name__} - {e}")
            failed.append(t.__name__)

    print(f"\n---------------------------------------------")
    if not failed:
        print("  Todos los tests OK. Fase 5 lista para uso premium.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
