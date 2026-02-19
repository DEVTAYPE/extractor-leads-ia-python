"""
Tests de Fase 1 — maps_extractor.py
Corre sin llamar a Apify (datos mock).

Ejecutar: python tests/test_maps_extractor.py
"""

import sys
import os
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.maps_extractor import _parse_item, _deduplicate, _build_lead_hash, _save_raw

PASS = "[OK]"
FAIL = "[FAIL]"

# ── Fixtures ──────────────────────────────────────────────────────────────────

RAW_ITEM_1 = {
    "title":        "Clinica Dental Lopez",
    "address":      "Calle Gran Via 10, Madrid",
    "city":         "Madrid",
    "postalCode":   "28013",
    "phone":        "+34 912 345 678",
    "website":      "https://clinicalopez.es",
    "totalScore":   4.7,
    "reviewsCount": 132,
    "categoryName": "Dentista",
    "lat":          40.4168,
    "lng":          -3.7038,
    "url":          "https://maps.google.com/?cid=123",
}

RAW_ITEM_2 = {
    "title":        "Fontaneria Martinez",
    "address":      "Avenida Diagonal 55, Barcelona",
    "city":         "Barcelona",
    "postalCode":   "08006",
    "phone":        "+34 932 111 222",
    "website":      "https://fontaneriamartinez.es",
    "totalScore":   4.2,
    "reviewsCount": 48,
    "categoryName": "Fontanero",
    "lat":          41.3954,
    "lng":          2.1527,
    "url":          "https://maps.google.com/?cid=456",
}

# Duplicado exacto de RAW_ITEM_1
RAW_ITEM_DUPE = dict(RAW_ITEM_1)


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_parse_item():
    lead = _parse_item(RAW_ITEM_1)

    assert lead["nombre"]      == "Clinica Dental Lopez",        f"nombre incorrecto: {lead['nombre']}"
    assert lead["direccion"]   == "Calle Gran Via 10, Madrid",   f"direccion incorrecta: {lead['direccion']}"
    assert lead["ciudad"]      == "Madrid",                      f"ciudad incorrecta: {lead['ciudad']}"
    assert lead["telefono"]    == "+34 912 345 678",             f"telefono incorrecto: {lead['telefono']}"
    assert lead["sitio_web"]   == "https://clinicalopez.es",     f"sitio_web incorrecto: {lead['sitio_web']}"
    assert lead["calificacion"]== 4.7,                           f"calificacion incorrecta: {lead['calificacion']}"
    assert lead["num_resenas"] == 132,                           f"num_resenas incorrecto: {lead['num_resenas']}"
    assert "_hash" in lead,                                      "_hash no generado"

    print(f"  {PASS} _parse_item — campos mapeados correctamente")


def test_hash_consistency():
    """El mismo negocio siempre genera el mismo hash."""
    h1 = _build_lead_hash("Clinica Dental Lopez", "Calle Gran Via 10, Madrid")
    h2 = _build_lead_hash("Clinica Dental Lopez", "Calle Gran Via 10, Madrid")
    assert h1 == h2, "Hash no es consistente para el mismo negocio"

    h3 = _build_lead_hash("Clinica Dental Lopez", "Otra Calle 99, Madrid")
    assert h1 != h3, "Hash no diferencia negocios distintos"

    print(f"  {PASS} _build_lead_hash — consistente e inequivoco")


def test_hash_case_insensitive():
    """El hash ignora mayusculas/minusculas y espacios extras."""
    h1 = _build_lead_hash("Clinica Dental Lopez", "Calle Gran Via 10")
    h2 = _build_lead_hash("CLINICA DENTAL LOPEZ", "calle gran via 10")
    assert h1 == h2, "Hash no es case-insensitive"

    print(f"  {PASS} _build_lead_hash — case-insensitive")


def test_deduplicate():
    leads = [_parse_item(RAW_ITEM_1), _parse_item(RAW_ITEM_2), _parse_item(RAW_ITEM_DUPE)]
    unique, num_dupes = _deduplicate(leads)

    assert len(unique)  == 2, f"Esperaba 2 unicos, obtuvo {len(unique)}"
    assert num_dupes    == 1, f"Esperaba 1 duplicado, obtuvo {num_dupes}"

    print(f"  {PASS} _deduplicate — detecta y filtra duplicados correctamente")


def test_missing_fields_become_none():
    """Campos que no existen en el raw se mapean como None."""
    raw_incompleto = {"title": "Negocio Sin Web", "address": "Calle X"}
    lead = _parse_item(raw_incompleto)

    assert lead["sitio_web"]    is None, f"sitio_web deberia ser None: {lead['sitio_web']}"
    assert lead["calificacion"] is None, f"calificacion deberia ser None: {lead['calificacion']}"
    assert lead["nombre"]       == "Negocio Sin Web"

    print(f"  {PASS} Campos faltantes -> None (no rompe el parser)")


def test_save_raw(tmp_path=None):
    """Verifica que _save_raw escribe un JSON valido."""
    leads = [_parse_item(RAW_ITEM_1), _parse_item(RAW_ITEM_2)]

    # Usamos un directorio temporal para no contaminar output/raw/
    import unittest.mock as mock
    with mock.patch("src.maps_extractor.Path") as MockPath:
        # Redirigir a tempdir
        real_path = tempfile.mkdtemp()
        MockPath.return_value = type("P", (), {
            "mkdir": lambda *a, **k: None,
            "__truediv__": lambda s, o: os.path.join(real_path, o),
        })()

    # Llamada real con el output dir real
    saved = _save_raw(leads, "Dentistas", "Madrid")
    assert saved.exists(),          f"Archivo no fue creado: {saved}"
    content = json.loads(saved.read_text(encoding="utf-8"))
    assert len(content) == 2,       f"JSON deberia tener 2 items: {len(content)}"

    print(f"  {PASS} _save_raw — JSON escrito y legible en {saved.name}")

    # Limpieza del archivo creado en output/raw/
    saved.unlink()


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus — Tests Fase 1: maps_extractor ===\n")

    tests = [
        test_parse_item,
        test_hash_consistency,
        test_hash_case_insensitive,
        test_deduplicate,
        test_missing_fields_become_none,
        test_save_raw,
    ]

    failed = []
    for t in tests:
        try:
            t()
        except Exception as e:
            print(f"  {FAIL} {t.__name__} — {e}")
            failed.append(t.__name__)

    print(f"\n---------------------------------------------")
    if not failed:
        print("  Todos los tests OK. Fase 1 lista para correr con Apify real.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
