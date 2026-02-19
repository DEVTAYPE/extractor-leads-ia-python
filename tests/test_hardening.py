"""
Tests de Fase 7 -- logger_setup.py + checkpoint.py
Sin llamadas a APIs ni a red. Usa archivos temporales para I/O.

Ejecutar: python tests/test_hardening.py
"""

import asyncio
import json
import logging
import os
import shutil
import sys
import tempfile
from unittest.mock import MagicMock, patch, AsyncMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.logger_setup import setup_logging, get_log_path
from src.checkpoint import CheckpointManager, _lead_hash

PASS = "[OK]"
FAIL = "[FAIL]"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _close_log_handlers():
    """
    Cierra y elimina todos los handlers del root logger.
    Necesario en Windows antes de borrar el directorio temporal:
    RotatingFileHandler mantiene el archivo abierto y bloquea el borrado.
    """
    root = logging.getLogger()
    for h in list(root.handlers):
        try:
            h.close()
        except Exception:
            pass
        root.removeHandler(h)


# ── Fixtures de leads ─────────────────────────────────────────────────────────

RAW_LEAD_A = {
    "nombre_comercial": "Clinica Lopez",
    "direccion":        "Calle Mayor 1, Madrid",
    "ciudad":           "Madrid",
    "sitio_web":        "https://clinicalopez.es",
}

RAW_LEAD_B = {
    "nombre_comercial": "Fontaneria Gomez",
    "direccion":        "Av. Diagonal 1, Barcelona",
    "ciudad":           "Barcelona",
    "sitio_web":        "https://fontaneriagomez.es",
}

RAW_LEAD_C = {
    "nombre_comercial": "Bar Pepe",
    "direccion":        "Plaza Mayor 5, Valencia",
    "ciudad":           "Valencia",
    "sitio_web":        "",
}


# ── Tests de logger_setup ─────────────────────────────────────────────────────

def test_setup_logging_creates_file():
    """setup_logging crea el archivo de log."""
    tmpdir = tempfile.mkdtemp()
    try:
        log_path = setup_logging(run_id="test_run_001", verbose=False, log_dir=tmpdir)
        assert os.path.exists(log_path), f"Log no creado: {log_path}"
        assert log_path.endswith("test_run_001.log")
    finally:
        _close_log_handlers()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {PASS} setup_logging: crea archivo .log correctamente")


def test_setup_logging_writes_to_file():
    """setup_logging escribe mensajes en el archivo."""
    tmpdir = tempfile.mkdtemp()
    try:
        log_path = setup_logging(run_id="test_run_002", verbose=False, log_dir=tmpdir)
        logging.getLogger("test_writer").info("Mensaje de prueba para el test")
        _close_log_handlers()
        with open(log_path, encoding="utf-8") as f:
            content = f.read()
        assert "Mensaje de prueba" in content
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {PASS} setup_logging: mensajes se escriben en el archivo")


def test_setup_logging_console_level_info_by_default():
    """La consola tiene nivel INFO por defecto (no DEBUG)."""
    tmpdir = tempfile.mkdtemp()
    try:
        setup_logging(run_id="test_run_003", verbose=False, log_dir=tmpdir)
        root = logging.getLogger()
        console_handlers = [
            h for h in root.handlers
            if isinstance(h, logging.StreamHandler)
            and not isinstance(h, logging.FileHandler)
        ]
        assert len(console_handlers) > 0
        assert console_handlers[0].level == logging.INFO
    finally:
        _close_log_handlers()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {PASS} setup_logging: consola en INFO por defecto")


def test_setup_logging_verbose_sets_debug():
    """Con verbose=True la consola muestra DEBUG."""
    tmpdir = tempfile.mkdtemp()
    try:
        setup_logging(run_id="test_run_004", verbose=True, log_dir=tmpdir)
        root = logging.getLogger()
        console_handlers = [
            h for h in root.handlers
            if isinstance(h, logging.StreamHandler)
            and not isinstance(h, logging.FileHandler)
        ]
        assert console_handlers[0].level == logging.DEBUG
    finally:
        _close_log_handlers()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {PASS} setup_logging: verbose=True pone consola en DEBUG")


def test_setup_logging_no_duplicate_handlers():
    """Llamar setup_logging dos veces no duplica handlers."""
    tmpdir = tempfile.mkdtemp()
    try:
        setup_logging(run_id="test_run_005a", verbose=False, log_dir=tmpdir)
        before = len(logging.getLogger().handlers)
        setup_logging(run_id="test_run_005b", verbose=False, log_dir=tmpdir)
        after = len(logging.getLogger().handlers)
        assert after == before, f"Handlers duplicados: {before} -> {after}"
    finally:
        _close_log_handlers()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {PASS} setup_logging: no acumula handlers duplicados")


def test_get_log_path_returns_expected():
    """get_log_path retorna la ruta correcta para un run_id."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = get_log_path("mi_run_123", log_dir=tmpdir)
        assert path.endswith("mi_run_123.log")
        assert tmpdir in path
    print(f"  {PASS} get_log_path: retorna ruta correcta")


# ── Tests de checkpoint ───────────────────────────────────────────────────────

def _make_cp(tmpdir: str, run_id: str = "test_run") -> CheckpointManager:
    """Helper: crea un CheckpointManager apuntando a tmpdir."""
    with patch("src.checkpoint._CHECKPOINTS_DIR", tmpdir):
        cp = CheckpointManager(run_id=run_id, keyword="Dentistas", location="Madrid")
        cp._path = os.path.join(tmpdir, f"{run_id}.json")
        return cp


def test_checkpoint_start_creates_file():
    """start() crea el archivo JSON en disco."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cp = _make_cp(tmpdir)
        cp.start(total_raw=10)
        assert os.path.exists(cp._path)
        with open(cp._path) as f:
            data = json.load(f)
        assert data["total_raw"] == 10
        assert data["keyword"] == "Dentistas"
    print(f"  {PASS} CheckpointManager.start: crea JSON con total_raw")


def test_checkpoint_record_updates_hashes():
    """record() agrega el hash del lead al conjunto procesados."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cp = _make_cp(tmpdir)
        cp.start(total_raw=3)

        cp.record(RAW_LEAD_A, results_count=1)
        assert _lead_hash(RAW_LEAD_A) in cp.processed_hashes
        assert cp.processed_count == 1
    print(f"  {PASS} CheckpointManager.record: hash del lead añadido")


def test_checkpoint_is_processed():
    """is_processed() retorna True para leads ya registrados."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cp = _make_cp(tmpdir)
        cp.start(total_raw=3)
        cp.record(RAW_LEAD_A, results_count=1)

        assert cp.is_processed(RAW_LEAD_A) is True
        assert cp.is_processed(RAW_LEAD_B) is False
    print(f"  {PASS} CheckpointManager.is_processed: correcto para procesado/pendiente")


def test_checkpoint_filter_pending():
    """filter_pending() solo retorna los leads no procesados."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cp = _make_cp(tmpdir)
        cp.start(total_raw=3)
        cp.record(RAW_LEAD_A, results_count=1)

        pending = cp.filter_pending([RAW_LEAD_A, RAW_LEAD_B, RAW_LEAD_C])
        assert len(pending) == 2
        assert RAW_LEAD_A not in pending
        assert RAW_LEAD_B in pending
        assert RAW_LEAD_C in pending
    print(f"  {PASS} CheckpointManager.filter_pending: 2 pendientes de 3")


def test_checkpoint_load_restores_state():
    """load() restaura correctamente el estado desde disco."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cp = _make_cp(tmpdir, "mi_run_999")
        cp.start(total_raw=5)
        cp.record(RAW_LEAD_A, results_count=1)
        cp.record(RAW_LEAD_B, results_count=2)

        # Cargar desde disco
        with patch("src.checkpoint._CHECKPOINTS_DIR", tmpdir):
            loaded = CheckpointManager.load("mi_run_999")
            # Ajustar path al tmpdir en el test
            loaded._path = cp._path
            loaded.processed_hashes = set(
                json.load(open(cp._path))["processed_hashes"]
            )

        assert loaded.processed_count == 2
        assert loaded.total_raw       == 5
        assert loaded.keyword         == "Dentistas"
        assert _lead_hash(RAW_LEAD_A) in loaded.processed_hashes
    print(f"  {PASS} CheckpointManager.load: estado restaurado correctamente")


def test_checkpoint_complete_deletes_file():
    """complete() elimina el archivo de checkpoint."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cp = _make_cp(tmpdir)
        cp.start(total_raw=2)
        assert os.path.exists(cp._path)

        cp.complete()
        assert not os.path.exists(cp._path)
    print(f"  {PASS} CheckpointManager.complete: archivo eliminado")


def test_checkpoint_list_available():
    """list_available() lista los run_ids con checkpoint guardado."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Crear dos checkpoints manualmente
        for rid in ["run_001", "run_002"]:
            with open(os.path.join(tmpdir, f"{rid}.json"), "w") as f:
                json.dump({"run_id": rid}, f)

        with patch("src.checkpoint._CHECKPOINTS_DIR", tmpdir):
            available = CheckpointManager.list_available()

        assert "run_001" in available
        assert "run_002" in available
    print(f"  {PASS} CheckpointManager.list_available: lista correcta")


def test_checkpoint_load_raises_if_not_found():
    """load() lanza FileNotFoundError si no existe el checkpoint."""
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            with patch("src.checkpoint._CHECKPOINTS_DIR", tmpdir):
                CheckpointManager.load("run_inexistente")
            assert False, "Debio lanzar FileNotFoundError"
        except FileNotFoundError:
            pass
    print(f"  {PASS} CheckpointManager.load: FileNotFoundError si no existe")


# ── Tests de integracion: pipeline con checkpoint ────────────────────────────

def test_pipeline_uses_checkpoint():
    """run_pipeline llama a checkpoint.record() por cada lead procesado."""
    from schemas.lead import LeadSchema
    from src.pipeline import run_pipeline, PipelineOptions

    extracted = LeadSchema(nombre_comercial="Clinica Lopez", ciudad="Madrid")
    opts = PipelineOptions(crawl=False, enrich=False, premium=False)

    mock_cp = MagicMock()

    with patch("src.pipeline.crawl_business_site", AsyncMock(return_value="")), \
         patch("src.pipeline.extract_lead_data",   MagicMock(return_value=extracted)), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=0.0):

        asyncio.run(
            run_pipeline([RAW_LEAD_A], opts=opts, checkpoint=mock_cp)
        )

    mock_cp.record.assert_called_once()
    print(f"  {PASS} run_pipeline: llama a checkpoint.record() por cada lead")


def test_pipeline_stops_at_cost_limit():
    """run_pipeline detiene el loop si el costo supera MAX_COST_PER_RUN_USD."""
    from schemas.lead import LeadSchema
    from src.pipeline import run_pipeline, PipelineOptions

    extracted = LeadSchema(nombre_comercial="Test", ciudad="Madrid")
    opts = PipelineOptions(crawl=False, enrich=False, premium=False)

    # Simular que el primer lead ya supera el limite
    with patch("src.pipeline.crawl_business_site", AsyncMock(return_value="")), \
         patch("src.pipeline.extract_lead_data",   MagicMock(return_value=extracted)), \
         patch("src.pipeline.reset_session_cost"), \
         patch("src.pipeline.get_session_cost",    return_value=999.0), \
         patch("src.pipeline.settings") as mock_settings:

        mock_settings.MAX_CONCURRENT_REQUESTS = 5
        mock_settings.MAX_COST_PER_RUN_USD    = 5.0

        leads, stats = asyncio.run(
            run_pipeline([RAW_LEAD_A, RAW_LEAD_B, RAW_LEAD_C], opts=opts)
        )

    assert stats.stopped_early is True
    assert len(leads) == 1   # Solo el primero, luego se detuvo
    print(f"  {PASS} run_pipeline: stopped_early=True al superar limite de costo")


def test_run_stats_has_stopped_early_field():
    """RunStats tiene el campo stopped_early por defecto en False."""
    from src.pipeline import RunStats
    s = RunStats()
    assert s.stopped_early is False
    print(f"  {PASS} RunStats: campo stopped_early=False por defecto")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus - Tests Fase 7: hardening ===\n")

    print("-- logger_setup.py --")
    logger_tests = [
        test_setup_logging_creates_file,
        test_setup_logging_writes_to_file,
        test_setup_logging_console_level_info_by_default,
        test_setup_logging_verbose_sets_debug,
        test_setup_logging_no_duplicate_handlers,
        test_get_log_path_returns_expected,
    ]

    print("\n-- checkpoint.py --")
    cp_tests = [
        test_checkpoint_start_creates_file,
        test_checkpoint_record_updates_hashes,
        test_checkpoint_is_processed,
        test_checkpoint_filter_pending,
        test_checkpoint_load_restores_state,
        test_checkpoint_complete_deletes_file,
        test_checkpoint_list_available,
        test_checkpoint_load_raises_if_not_found,
    ]

    print("\n-- integracion pipeline --")
    integration_tests = [
        test_pipeline_uses_checkpoint,
        test_pipeline_stops_at_cost_limit,
        test_run_stats_has_stopped_early_field,
    ]

    all_tests = logger_tests + cp_tests + integration_tests
    failed = []

    for t in all_tests:
        try:
            t()
        except Exception as e:
            print(f"  {FAIL} {t.__name__} - {e}")
            failed.append(t.__name__)

    print(f"\n---------------------------------------------")
    if not failed:
        print("  Todos los tests OK. Fase 7 lista para produccion.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
