"""
LocalNexus Intelligence Pipeline
CLI Entry Point -- Fase 6 / Fase 7 (logging + checkpoints)

Uso:
    python main.py --keyword "Dentistas" --location "Madrid" --max 50
    python main.py --keyword "Dentistas" --lat -12.0907 --lng -77.0428 --radius 1.5 --max 50
    python main.py --keyword "Fontaneros" --location "Barcelona" --max 10 --no-premium
    python main.py --resume 20260219_1430_dentistas   # reanudar run interrumpido
"""

import asyncio
import datetime
import os
from typing import Optional

import typer

app = typer.Typer(
    name="localnexus",
    help="LocalNexus Intelligence Pipeline -- Prospeccion B2B local con IA",
    add_completion=False,
)


def _make_run_id(keyword: str) -> str:
    """Genera un identificador unico de run: YYYYMMDD_HHMM_<keyword_slug>."""
    ts   = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    slug = keyword.lower().replace(" ", "_")[:20]
    return f"{ts}_{slug}"


@app.command()
def run(
    keyword: str = typer.Option(
        ..., "--keyword", "-k",
        help="Termino de busqueda (ej: 'Dentistas', 'Fontaneros')",
    ),
    location: str = typer.Option(
        "", "--location", "-l",
        help="Ciudad o zona geografica (ej: 'Madrid', 'Barcelona'). Ignorado si se usan --lat / --lng.",
    ),
    lat: Optional[float] = typer.Option(
        None, "--lat",
        help="Latitud del punto central (ej: -12.0907). Requiere --lng.",
    ),
    lng: Optional[float] = typer.Option(
        None, "--lng",
        help="Longitud del punto central (ej: -77.0428). Requiere --lat.",
    ),
    radius: float = typer.Option(
        1.0, "--radius", "-r",
        help="Radio de busqueda en km cuando se usan coordenadas (default: 1.0, min: 0.5).",
    ),
    max_results: int = typer.Option(
        10, "--max", "-m",
        help="Maximo de leads a extraer de Google Maps",
    ),
    no_crawl: bool = typer.Option(
        False, "--no-crawl",
        help="Saltar el web crawl (Fase 2) -- solo datos de Maps",
    ),
    no_enrich: bool = typer.Option(
        False, "--no-enrich",
        help="Saltar enriquecimiento DuckDuckGo (Fase 4)",
    ),
    no_premium: bool = typer.Option(
        False, "--no-premium",
        help="Saltar modulos premium: email_validator, scorer, icebreaker (Fase 5)",
    ),
    no_sheets: bool = typer.Option(
        False, "--no-sheets",
        help="No exportar a Google Sheets (exporta solo a CSV/JSON local)",
    ),
    resume: str = typer.Option(
        "", "--resume",
        help="run_id de un run interrumpido para reanudar (ej: 20260219_1430_dentistas)",
    ),
    output_dir: str = typer.Option(
        "output/results", "--output", "-o",
        help="Carpeta donde guardar los archivos CSV y JSON",
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v",
        help="Activar logs detallados (DEBUG)",
    ),
) -> None:
    """
    Ejecuta el pipeline completo de prospeccion B2B local.

    Fases ejecutadas:

    \b
      Fase 1 -- Extraccion Google Maps (Apify)
      Fase 2 -- Web Crawl de cada sitio web
      Fase 3 -- Extraccion de datos con IA (GPT-4o-mini)
      Fase 4 -- Enriquecimiento externo (DuckDuckGo)
      Fase 5 -- Email verification + Lead scoring + Icebreaker
      Fase 6 -- Exportacion a CSV / JSON / Google Sheets
      Fase 7 -- Logging a archivo + Checkpoints + Alerta de costo

    \b
    Ejemplos (modo texto):
      python main.py -k "Dentistas" -l "Madrid" -m 50
      python main.py -k "Fontaneros" -l "Barcelona" --no-premium --no-sheets

    \b
    Ejemplos (modo coordenadas):
      python main.py -k "Dentistas" --lat -12.0907 --lng -77.0428 --radius 1.0 -m 20
      python main.py -k "Farmacias" --lat -12.0464 --lng -77.0428 --radius 0.5 -m 10

    \b
    Otros:
      python main.py -k "Clinicas" -l "Valencia" -m 100 -v
      python main.py --resume 20260219_1430_dentistas
    """
    # ── Validar modo de ubicacion ─────────────────────────────────────────────
    using_coords = lat is not None or lng is not None
    if using_coords:
        if lat is None or lng is None:
            print("[Error] --lat y --lng deben usarse juntos.")
            raise typer.Exit(1)
        if radius < 0.5:
            print(f"[Error] --radius minimo es 0.5 km (recibido: {radius}).")
            raise typer.Exit(1)
    elif not location.strip():
        print("[Error] Debes proporcionar --location (texto) O el par --lat + --lng (coordenadas).")
        raise typer.Exit(1)

    run_id = resume.strip() if resume.strip() else _make_run_id(keyword)

    # Inicializar logging (consola + archivo logs/<run_id>.log)
    from src.logger_setup import setup_logging
    log_path = setup_logging(run_id=run_id, verbose=verbose)
    print(f"[Log] {log_path}\n")

    asyncio.run(
        _run_async(
            run_id=run_id,
            keyword=keyword,
            location=location,
            lat=lat,
            lng=lng,
            radius=radius,
            max_results=max_results,
            do_crawl=not no_crawl,
            do_enrich=not no_enrich,
            do_premium=not no_premium,
            do_sheets=not no_sheets,
            output_dir=output_dir,
            is_resume=bool(resume.strip()),
        )
    )


async def _run_async(
    run_id: str,
    keyword: str,
    location: str,
    lat: Optional[float],
    lng: Optional[float],
    radius: float,
    max_results: int,
    do_crawl: bool,
    do_enrich: bool,
    do_premium: bool,
    do_sheets: bool,
    output_dir: str,
    is_resume: bool,
) -> None:
    import logging
    from config import settings
    from src.maps_extractor import extract_maps_leads
    from src.pipeline import run_pipeline, PipelineOptions
    from src.checkpoint import CheckpointManager
    from src.exporter import (
        save_csv, save_json,
        sync_lead_to_sheets, setup_sheets_header,
    )

    log = logging.getLogger(__name__)

    print("\n========================================")
    print("  LocalNexus Intelligence Pipeline")
    print("========================================")
    print(f"  run_id:   {run_id}")
    print(f"  keyword:  {keyword}")
    if lat is not None:
        print(f"  location: coords ({lat}, {lng})  radio={radius}km")
    else:
        print(f"  location: {location}")
    print(f"  max:      {max_results}")
    print(f"  fases:    crawl={do_crawl} enrich={do_enrich} premium={do_premium}")
    print(f"  export:   local=SI sheets={do_sheets}")
    if is_resume:
        print(f"  modo:     RESUMIENDO run interrumpido")
    print("========================================\n")

    # -- Checkpoint: cargar si es resume, crear si es nuevo -------------------
    cp = None
    previous_leads: list = []

    if is_resume:
        try:
            cp = CheckpointManager.load(run_id)
            print(
                f"[Checkpoint] Reanudando: {cp.processed_count}/{cp.total_raw} "
                f"leads ya procesados.\n"
            )
            # Cargar resultados previos si el archivo existe
            if cp.results_filepath and os.path.exists(cp.results_filepath):
                import json
                from schemas.lead import LeadSchema
                with open(cp.results_filepath, encoding="utf-8") as f:
                    raw_list = json.load(f)
                previous_leads = [LeadSchema(**d) for d in raw_list]
                print(f"[Checkpoint] {len(previous_leads)} leads previos cargados.\n")
        except FileNotFoundError as e:
            print(f"[Checkpoint] {e}")
            return

    # -- Fase 1: Google Maps ---------------------------------------------------
    if lat is not None:
        print(f"[Fase 1] Extrayendo leads para '{keyword}' en coords ({lat}, {lng}) radio={radius}km...")
    else:
        print(f"[Fase 1] Extrayendo leads para '{keyword}' en '{location}'...")
    raw_leads = extract_maps_leads(
        keyword, location,
        max_results=max_results,
        lat=lat, lng=lng, radius_km=radius,
    )

    if not raw_leads:
        print("[Fase 1] Sin resultados. Verifica APIFY_API_TOKEN y los parametros.")
        return

    print(f"[Fase 1] {len(raw_leads)} leads encontrados.\n")

    # Filtrar pendientes si hay checkpoint activo
    if cp is not None:
        raw_leads = cp.filter_pending(raw_leads)
        if not raw_leads:
            print("[Checkpoint] Todos los leads ya fueron procesados.")
            return
    else:
        cp = CheckpointManager(run_id, keyword, location)
        cp.start(total_raw=len(raw_leads))

    # -- Inicializar Google Sheets --------------------------------------------
    sheets_active = False
    if do_sheets and settings.GOOGLE_SPREADSHEET_ID:
        try:
            setup_sheets_header(settings.GOOGLE_SPREADSHEET_ID)
            sheets_active = True
            print("[Sheets] Hoja inicializada correctamente.\n")
        except Exception as e:
            print(f"[Sheets] No disponible ({e}). Continuando sin Sheets.\n")

    # -- Callback: exportar cada lead a Sheets en tiempo real -----------------
    def on_lead_done(lead, _idx):
        if sheets_active:
            sync_lead_to_sheets(lead, settings.GOOGLE_SPREADSHEET_ID)

    # -- Fases 2-5: pipeline --------------------------------------------------
    opts = PipelineOptions(
        crawl=do_crawl,
        enrich=do_enrich,
        premium=do_premium,
    )

    leads, stats = await run_pipeline(
        raw_leads, opts=opts, on_lead_done=on_lead_done, checkpoint=cp
    )

    # Combinar con resultados previos si es resume
    all_leads = previous_leads + leads

    if not all_leads:
        print("\n[Pipeline] Sin leads procesados. Fin.")
        stats.print_summary()
        return

    # -- Exportar a CSV y JSON ------------------------------------------------
    slug = keyword.lower().replace(" ", "_")[:20]
    ts   = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    os.makedirs(output_dir, exist_ok=True)

    csv_path  = os.path.join(output_dir, f"{ts}_{slug}.csv")
    json_path = os.path.join(output_dir, f"{ts}_{slug}.json")

    save_csv(all_leads, csv_path)
    save_json(all_leads, json_path)

    # Registrar ruta de resultados en checkpoint y cerrarlo si completado
    cp.set_results_path(json_path)
    if not stats.stopped_early:
        cp.complete()
        log.info(f"Run completado. Checkpoint eliminado.")
    else:
        if lat is not None:
            resume_cmd = (
                f"python main.py --resume {run_id} "
                f"-k \"{keyword}\" --lat {lat} --lng {lng} --radius {radius}"
            )
        else:
            resume_cmd = (
                f"python main.py --resume {run_id} "
                f"-k \"{keyword}\" -l \"{location}\""
            )
        log.warning(f"Run detenido por costo. Checkpoint conservado para reanudar: {resume_cmd}")
        print(f"\n[Checkpoint] Para reanudar: {resume_cmd}")

    # -- Resumen final --------------------------------------------------------
    stats.print_summary()


if __name__ == "__main__":
    app()
