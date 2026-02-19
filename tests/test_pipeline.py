"""
Tests de Fase 6 -- pipeline.py + exporter.py
Corre sin llamadas reales a APIs ni a DuckDuckGo (mocks).

Ejecutar: python tests/test_pipeline.py
"""

import asyncio
import csv
import json
import os
import sys
import tempfile
from unittest.mock import MagicMock, patch, AsyncMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemas.lead import LeadSchema
from src.pipeline import run_pipeline, PipelineOptions, RunStats, _process_single
from src.exporter import save_csv, save_json, sync_lead_to_sheets

PASS = "[OK]"
FAIL = "[FAIL]"


# ── Fixtures ──────────────────────────────────────────────────────────────────

RAW_LEAD_1 = {
    "nombre_comercial": "Clinica Lopez",
    "ciudad":           "Madrid",
    "telefono":         "+34 910 000 001",
    "sitio_web":        "https://clinicalopez.es",
    "direccion":        "Calle Mayor 1, Madrid",
}

RAW_LEAD_2 = {
    "nombre_comercial": "Fontaneria Gomez",
    "ciudad":           "Barcelona",
    "telefono":         "+34 932 000 001",
    "sitio_web":        "https://fontaneriago.es",
    "direccion":        "Av. Diagonal 1, Barcelona",
}

RAW_LEAD_NO_WEB = {
    "nombre_comercial": "Bar Pepe",
    "ciudad":           "Valencia",
    "telefono":         "+34 960 000 001",
    "sitio_web":        "",
}

LEAD_EXTRACTED = LeadSchema(
    nombre_comercial = "Clinica Lopez",
    ciudad           = "Madrid",
    email_general    = "info@clinicalopez.es",
    nombre_dueno     = "Dr. Antonio Lopez",
    servicios        = ["Ortodoncia", "Implantes"],
    calificacion     = 4.8,
    num_resenas      = 150,
)


def _make_mock_pipeline_deps(extracted_lead=None):
    """
    Retorna un dict de patches para todas las dependencias del pipeline:
    crawl_business_site, extract_lead_data, enrich_lead,
    verify_email, score_lead, generate_icebreaker.
    """
    if extracted_lead is None:
        extracted_lead = LEAD_EXTRACTED

    return {
        "crawl":   AsyncMock(return_value="Texto del sitio web de prueba"),
        "extract": MagicMock(return_value=extracted_lead),
        "enrich":  MagicMock(return_value=extracted_lead),
        "verify":  MagicMock(return_value="verified"),
        "score":   MagicMock(return_value=65),
        "ice":     MagicMock(return_value="Vi que Clinica Lopez tiene 150 resenas en Madrid."),
    }


# ── Tests de RunStats ─────────────────────────────────────────────────────────

def test_run_stats_defaults():
    """RunStats tiene valores iniciales esperados."""
    s = RunStats()
    assert s.total == 0
    assert s.procesados == 0
    assert s.errores == 0
    assert s.costo_usd == 0.0
    print(f"  {PASS} RunStats: valores por defecto correctos")


def test_run_stats_print_summary_no_crash():
    """print_summary no lanza excepcion con stats vacias."""
    s = RunStats(total=10, procesados=8, con_email=5, costo_usd=0.04, tiempo_seg=45.2)
    # Redirigir stdout para evitar salida en tests
    import io
    old = sys.stdout
    sys.stdout = io.StringIO()
    try:
        s.print_summary()
    finally:
        sys.stdout = old
    print(f"  {PASS} RunStats.print_summary: no lanza excepcion")


# ── Tests de PipelineOptions ──────────────────────────────────────────────────

def test_pipeline_options_defaults():
    """PipelineOptions tiene todos los flags activos por defecto."""
    opts = PipelineOptions()
    assert opts.crawl   is True
    assert opts.enrich  is True
    assert opts.premium is True
    assert opts.max_enrich_searches == 2
    print(f"  {PASS} PipelineOptions: todos los flags activos por defecto")


def test_pipeline_options_can_disable():
    """Se puede desactivar cada flag individualmente."""
    opts = PipelineOptions(crawl=False, enrich=False, premium=False)
    assert not opts.crawl
    assert not opts.enrich
    assert not opts.premium
    print(f"  {PASS} PipelineOptions: flags desactivables individualmente")


# ── Tests de _process_single ──────────────────────────────────────────────────

def test_process_single_returns_lead():
    """_process_single retorna LeadSchema con mocks correctos."""
    opts  = PipelineOptions(enrich=False, premium=False)
    mocks = _make_mock_pipeline_deps()

    with patch("src.pipeline.extract_lead_data", mocks["extract"]):
        result = _process_single(RAW_LEAD_1, "Texto del sitio", opts)

    assert isinstance(result, LeadSchema)
    mocks["extract"].assert_called_once()
    print(f"  {PASS} _process_single: retorna LeadSchema")


def test_process_single_handles_exception():
    """_process_single retorna None si extract_lead_data lanza excepcion."""
    opts = PipelineOptions(enrich=False, premium=False)

    with patch("src.pipeline.extract_lead_data", side_effect=RuntimeError("API down")):
        result = _process_single(RAW_LEAD_1, "Texto", opts)

    assert result is None
    print(f"  {PASS} _process_single: retorna None si extraccion falla")


def test_process_single_skips_enrich_if_disabled():
    """_process_single no llama a enrich_lead si opts.enrich=False."""
    opts  = PipelineOptions(enrich=False, premium=False)
    mocks = _make_mock_pipeline_deps()

    with patch("src.pipeline.extract_lead_data", mocks["extract"]), \
         patch("src.pipeline.enrich_lead",       mocks["enrich"]):
        _process_single(RAW_LEAD_1, "Texto", opts)

    mocks["enrich"].assert_not_called()
    print(f"  {PASS} _process_single: omite enrich cuando opts.enrich=False")


def test_process_single_skips_premium_if_disabled():
    """_process_single no llama a verify_email si opts.premium=False."""
    opts  = PipelineOptions(enrich=False, premium=False)
    mocks = _make_mock_pipeline_deps()

    with patch("src.pipeline.extract_lead_data", mocks["extract"]), \
         patch("src.pipeline.verify_email",      mocks["verify"]):
        _process_single(RAW_LEAD_1, "Texto", opts)

    mocks["verify"].assert_not_called()
    print(f"  {PASS} _process_single: omite premium cuando opts.premium=False")


# ── Tests de run_pipeline ─────────────────────────────────────────────────────

def test_run_pipeline_returns_leads_and_stats():
    """run_pipeline retorna lista de leads y RunStats correctos."""
    mocks = _make_mock_pipeline_deps()
    opts  = PipelineOptions(enrich=False, premium=False)

    with patch("src.pipeline.crawl_business_site", mocks["crawl"]), \
         patch("src.pipeline.extract_lead_data",   mocks["extract"]), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=0.0001):

        leads, stats = asyncio.run(
            run_pipeline([RAW_LEAD_1, RAW_LEAD_2], opts=opts)
        )

    assert len(leads) == 2
    assert stats.procesados == 2
    assert stats.total      == 2
    assert stats.errores    == 0
    print(f"  {PASS} run_pipeline: retorna {len(leads)} leads, stats.procesados=2")


def test_run_pipeline_skips_crawl_for_no_web():
    """Lead sin sitio_web no intenta crawl."""
    mocks = _make_mock_pipeline_deps()
    opts  = PipelineOptions(crawl=True, enrich=False, premium=False)

    with patch("src.pipeline.crawl_business_site", mocks["crawl"]), \
         patch("src.pipeline.extract_lead_data",   mocks["extract"]), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=0.0):

        leads, stats = asyncio.run(
            run_pipeline([RAW_LEAD_NO_WEB], opts=opts)
        )

    # crawl no debe haberse llamado (url vacia)
    mocks["crawl"].assert_not_called()
    assert stats.procesados == 1
    print(f"  {PASS} run_pipeline: no crawlea leads sin sitio_web")


def test_run_pipeline_calls_on_lead_done():
    """run_pipeline llama al callback on_lead_done por cada lead."""
    mocks    = _make_mock_pipeline_deps()
    opts     = PipelineOptions(enrich=False, premium=False)
    callback = MagicMock()

    with patch("src.pipeline.crawl_business_site", mocks["crawl"]), \
         patch("src.pipeline.extract_lead_data",   mocks["extract"]), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=0.0):

        asyncio.run(
            run_pipeline([RAW_LEAD_1, RAW_LEAD_2], opts=opts, on_lead_done=callback)
        )

    assert callback.call_count == 2
    print(f"  {PASS} run_pipeline: on_lead_done llamado {callback.call_count} veces")


def test_run_pipeline_handles_partial_failures():
    """Si un lead falla, el resto se procesa igual."""
    mocks = _make_mock_pipeline_deps()
    opts  = PipelineOptions(enrich=False, premium=False)

    call_count = 0
    def extract_sometimes_fails(text, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("Error en primer lead")
        return LEAD_EXTRACTED

    with patch("src.pipeline.crawl_business_site", mocks["crawl"]), \
         patch("src.pipeline.extract_lead_data",   extract_sometimes_fails), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=0.0):

        leads, stats = asyncio.run(
            run_pipeline([RAW_LEAD_1, RAW_LEAD_2], opts=opts)
        )

    assert stats.procesados == 1
    assert stats.errores    == 1
    assert len(leads)       == 1
    print(f"  {PASS} run_pipeline: procesa parcialmente si un lead falla (1/2)")


def test_run_pipeline_tracks_email_stats():
    """run_pipeline cuenta los leads con email."""
    mocks = _make_mock_pipeline_deps()   # LEAD_EXTRACTED tiene email_general
    opts  = PipelineOptions(enrich=False, premium=False)

    with patch("src.pipeline.crawl_business_site", mocks["crawl"]), \
         patch("src.pipeline.extract_lead_data",   mocks["extract"]), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=0.0):

        _, stats = asyncio.run(run_pipeline([RAW_LEAD_1], opts=opts))

    assert stats.con_email == 1
    print(f"  {PASS} run_pipeline: cuenta leads con email correctamente")


# ── Tests de exporter ─────────────────────────────────────────────────────────

def test_save_csv_creates_file():
    """save_csv crea un archivo CSV con encabezados y filas."""
    leads = [LEAD_EXTRACTED]
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
        path = f.name
    try:
        result = save_csv(leads, path)
        assert os.path.exists(result)

        with open(result, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows   = list(reader)

        assert len(rows) == 1
        assert rows[0]["nombre_comercial"] == "Clinica Lopez"
        assert rows[0]["email_general"]    == "info@clinicalopez.es"
        print(f"  {PASS} save_csv: archivo CSV creado con 1 fila correcta")
    finally:
        os.unlink(path)


def test_save_csv_empty_list():
    """save_csv con lista vacia no genera archivo de datos (no crash)."""
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
        path = f.name
    try:
        result = save_csv([], path)
        # No crash; retorna la ruta aunque no escriba nada
        assert result == path
        print(f"  {PASS} save_csv: no falla con lista vacia")
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_save_json_creates_file():
    """save_json crea un archivo JSON con estructura correcta."""
    leads = [LEAD_EXTRACTED]
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        path = f.name
    try:
        result = save_json(leads, path)
        assert os.path.exists(result)

        with open(result, encoding="utf-8") as f:
            data = json.load(f)

        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["nombre_comercial"] == "Clinica Lopez"
        assert data[0]["email_general"]    == "info@clinicalopez.es"
        assert isinstance(data[0]["servicios"], list)  # JSON mantiene arrays
        print(f"  {PASS} save_json: archivo JSON creado con estructura correcta")
    finally:
        os.unlink(path)


def test_save_json_preserves_lists():
    """save_json mantiene las listas como arrays (diferencia vs CSV)."""
    lead  = LeadSchema(nombre_comercial="Test", servicios=["A", "B", "C"])
    leads = [lead]
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        path = f.name
    try:
        save_json(leads, path)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        assert data[0]["servicios"] == ["A", "B", "C"]
        print(f"  {PASS} save_json: listas se mantienen como arrays JSON")
    finally:
        os.unlink(path)


def test_save_csv_flattens_lists():
    """save_csv aplana las listas con ' | ' (via to_export_dict)."""
    lead  = LeadSchema(nombre_comercial="Test", servicios=["A", "B", "C"])
    leads = [lead]
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w") as f:
        path = f.name
    try:
        save_csv(leads, path)
        with open(path, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows   = list(reader)
        assert rows[0]["servicios"] == "A | B | C"
        print(f"  {PASS} save_csv: listas aplanadas con ' | ' en CSV")
    finally:
        os.unlink(path)


def test_sync_lead_to_sheets_fails_gracefully():
    """sync_lead_to_sheets retorna False si Sheets no esta configurado."""
    lead = LEAD_EXTRACTED
    with patch("src.exporter._get_sheets_client", side_effect=ValueError("no config")):
        result = sync_lead_to_sheets(lead, "fake_spreadsheet_id")
    assert result is False
    print(f"  {PASS} sync_lead_to_sheets: retorna False si Sheets no disponible")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus - Tests Fase 6: pipeline + exporter ===\n")

    print("-- pipeline.py --")
    pipeline_tests = [
        test_run_stats_defaults,
        test_run_stats_print_summary_no_crash,
        test_pipeline_options_defaults,
        test_pipeline_options_can_disable,
        test_process_single_returns_lead,
        test_process_single_handles_exception,
        test_process_single_skips_enrich_if_disabled,
        test_process_single_skips_premium_if_disabled,
        test_run_pipeline_returns_leads_and_stats,
        test_run_pipeline_skips_crawl_for_no_web,
        test_run_pipeline_calls_on_lead_done,
        test_run_pipeline_handles_partial_failures,
        test_run_pipeline_tracks_email_stats,
    ]

    print("\n-- exporter.py --")
    exporter_tests = [
        test_save_csv_creates_file,
        test_save_csv_empty_list,
        test_save_json_creates_file,
        test_save_json_preserves_lists,
        test_save_csv_flattens_lists,
        test_sync_lead_to_sheets_fails_gracefully,
    ]

    all_tests = pipeline_tests + exporter_tests
    failed = []

    for t in all_tests:
        try:
            t()
        except Exception as e:
            print(f"  {FAIL} {t.__name__} - {e}")
            failed.append(t.__name__)

    print(f"\n---------------------------------------------")
    if not failed:
        print("  Todos los tests OK. Fase 6 lista para pipeline real.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
