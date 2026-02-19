"""
Fase 6 -- Pipeline Orquestado
Fase 7 -- Checkpoint + Alerta de costo integrados

Conecta todas las fases para procesar un lote de leads de principio a fin:
  Fase 1 result (dict) -> Fase 2 (crawl) -> Fase 3 (AI) -> Fase 4 (enrich) -> Fase 5 (premium)

Exportacion a CSV/JSON/Sheet se hace en src/exporter.py.
Checkpoints se guardan en output/checkpoints/ via src/checkpoint.py.

Uso:
    from src.pipeline import run_pipeline, PipelineOptions
    leads, stats = asyncio.run(run_pipeline(raw_leads))

    # Con checkpoint (Fase 7):
    from src.checkpoint import CheckpointManager
    cp = CheckpointManager(run_id, keyword, location)
    cp.start(total_raw=len(raw_leads))
    leads, stats = asyncio.run(run_pipeline(raw_leads, checkpoint=cp))
"""

import asyncio
import logging
import time
from dataclasses import dataclass

from config import settings
from schemas.lead import LeadSchema
from src.web_crawler     import crawl_business_site
from src.ai_extractor    import extract_lead_data, get_session_cost, reset_session_cost
from src.enricher        import enrich_lead
from src.email_validator import verify_email
from src.lead_scorer     import score_lead
from src.icebreaker      import generate_icebreaker

logger = logging.getLogger(__name__)


# ── Estadisticas del run ──────────────────────────────────────────────────────

@dataclass
class RunStats:
    """Acumula metricas del run para el resumen final."""
    total:           int   = 0
    procesados:      int   = 0
    con_email:       int   = 0
    con_dueno:       int   = 0
    emails_verified: int   = 0
    errores:         int   = 0
    costo_usd:       float = 0.0
    tiempo_seg:      float = 0.0
    stopped_early:   bool  = False   # True si se detuvo por limite de costo

    def print_summary(self) -> None:
        print("\n========================================")
        print("  LocalNexus -- Resumen del run")
        print("========================================")
        print(f"  Total leads:      {self.total}")
        print(f"  Procesados OK:    {self.procesados}")
        print(f"  Con email:        {self.con_email}")
        print(f"  Con nombre dueno: {self.con_dueno}")
        print(f"  Emails verified:  {self.emails_verified}")
        print(f"  Errores:          {self.errores}")
        print(f"  Costo total:      ${self.costo_usd:.4f} USD")
        print(f"  Tiempo total:     {self.tiempo_seg:.1f}s")
        if self.procesados > 0:
            cpl = self.costo_usd / self.procesados
            print(f"  Costo por lead:   ${cpl:.4f} USD")
        if self.stopped_early:
            print(f"  ADVERTENCIA:      Run detenido por limite de costo")
        print("========================================\n")


# ── Opciones del pipeline ─────────────────────────────────────────────────────

@dataclass
class PipelineOptions:
    """Flags para activar/desactivar etapas del pipeline."""
    crawl:               bool = True   # Fase 2: web crawl
    enrich:              bool = True   # Fase 4: DuckDuckGo enrichment
    premium:             bool = True   # Fase 5: email_validator + scorer + icebreaker
    max_enrich_searches: int  = 2      # Limite de busquedas por lead en Fase 4
    icebreaker_min_score: int = 20     # Score minimo para generar icebreaker


# ── Utiles internos ───────────────────────────────────────────────────────────

async def _crawl_safe(url: str) -> str:
    """Crawl con manejo de errores; retorna '' si falla."""
    try:
        return await crawl_business_site(url)
    except Exception as e:
        logger.warning(f"Crawl fallido para '{url}': {e}")
        return ""


def _apply_premium(lead: LeadSchema, opts: PipelineOptions) -> LeadSchema:
    """Aplica los modulos Premium (Fase 5) al lead."""
    lead_dict = lead.model_dump()

    # Verificar email
    email = lead.email_general or lead.email_personal
    if email:
        lead_dict["email_status"] = verify_email(email)
        lead = LeadSchema(**lead_dict)
        lead_dict = lead.model_dump()

    # Calcular score (ya con email_status incluido)
    lead_dict["lead_score"] = score_lead(lead)
    lead = LeadSchema(**lead_dict)
    lead_dict = lead.model_dump()

    # Generar icebreaker solo si el score supera el umbral
    if lead.lead_score and lead.lead_score >= opts.icebreaker_min_score:
        ice = generate_icebreaker(lead)
        if ice:
            lead_dict["icebreaker"] = ice
            lead = LeadSchema(**lead_dict)

    return lead


def _process_single(
    raw_lead: dict,
    crawled_text: str,
    opts: PipelineOptions,
) -> LeadSchema | None:
    """
    Ejecuta las Fases 3-5 para un lead ya crawleado.
    Retorna None si ocurre un error critico.
    """
    nombre = raw_lead.get("nombre_comercial") or raw_lead.get("nombre_legal", "")
    ciudad = raw_lead.get("ciudad", "")

    try:
        # Fase 3: extraccion con IA
        lead = extract_lead_data(crawled_text, lead_context=raw_lead)

        # Fase 4: enriquecimiento externo
        if opts.enrich and nombre:
            lead = enrich_lead(
                lead, nombre=nombre, ciudad=ciudad,
                max_searches=opts.max_enrich_searches,
            )

        # Fase 5: modulos premium
        if opts.premium:
            lead = _apply_premium(lead, opts)

        return lead

    except Exception as e:
        logger.error(f"Error procesando '{nombre}': {e}", exc_info=True)
        return None


# ── Funcion principal ─────────────────────────────────────────────────────────

async def run_pipeline(
    raw_leads: list[dict],
    opts: PipelineOptions | None = None,
    on_lead_done=None,
    checkpoint=None,
) -> tuple[list[LeadSchema], RunStats]:
    """
    Procesa un lote de leads a traves de todas las fases.

    Arquitectura:
        - Fase 2 (web crawl) corre en paralelo con asyncio.Semaphore.
        - Fases 3-5 corren secuencialmente para controlar costos de IA.

    Args:
        raw_leads:    Lista de dicts de Fase 1 (Google Maps).
        opts:         Opciones para activar/desactivar etapas.
        on_lead_done: Callback `fn(lead, index)` llamado tras cada lead.
                      Util para exportar a Sheets en tiempo real.
        checkpoint:   CheckpointManager opcional (Fase 7). Si se pasa,
                      guarda progreso lead a lead y permite reanudar.

    Returns:
        Tupla (lista_de_leads_enriquecidos, estadisticas_del_run).
    """
    if opts is None:
        opts = PipelineOptions()

    stats = RunStats(total=len(raw_leads))
    results: list[LeadSchema] = []
    reset_session_cost()
    t_start = time.time()

    logger.info(f"Pipeline iniciado: {len(raw_leads)} leads | opts={opts}")

    # ── Fase 2: crawl en paralelo con semaforo ────────────────────────────────
    semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_REQUESTS)

    async def crawl_with_sem(raw_lead: dict) -> str:
        url = raw_lead.get("sitio_web", "")
        if not url or not opts.crawl:
            return ""
        async with semaphore:
            return await _crawl_safe(url)

    print(f"\n[Pipeline] Crawleando {len(raw_leads)} sitios web...")
    crawled_texts = await asyncio.gather(*[crawl_with_sem(r) for r in raw_leads])

    # ── Fases 3-5: procesamiento secuencial ──────────────────────────────────
    print(f"[Pipeline] Extrayendo y enriqueciendo {len(raw_leads)} leads...\n")

    for i, (raw_lead, text) in enumerate(zip(raw_leads, crawled_texts), 1):
        nombre = (
            raw_lead.get("nombre_comercial")
            or raw_lead.get("nombre_legal")
            or "Lead"
        )
        print(f"  [{i}/{stats.total}] {nombre}...", end=" ", flush=True)

        lead = _process_single(raw_lead, text, opts)

        if lead is None:
            stats.errores += 1
            print("ERROR")
            continue

        stats.procesados += 1
        if lead.email_general or lead.email_personal:
            stats.con_email += 1
        if lead.nombre_dueno:
            stats.con_dueno += 1
        if lead.email_status == "verified":
            stats.emails_verified += 1

        score_str = f"score={lead.lead_score}" if lead.lead_score else "score=n/a"
        email_str = "email=OK" if (lead.email_general or lead.email_personal) else "email=--"
        print(f"OK | {email_str} | {score_str}")

        results.append(lead)

        # Guardar checkpoint tras cada lead (Fase 7)
        if checkpoint is not None:
            checkpoint.record(raw_lead, results_count=len(results))

        if on_lead_done:
            on_lead_done(lead, i)

        # Alerta y parada por limite de costo (Fase 7)
        current_cost = get_session_cost()
        if current_cost >= settings.MAX_COST_PER_RUN_USD:
            logger.warning(
                f"LIMITE DE COSTO alcanzado: ${current_cost:.4f} >= "
                f"${settings.MAX_COST_PER_RUN_USD} | "
                f"Deteniendo pipeline en lead {i}/{stats.total}"
            )
            print(
                f"\n  [ALERTA] Costo ${current_cost:.4f} supera el limite "
                f"${settings.MAX_COST_PER_RUN_USD}. Pipeline detenido."
            )
            stats.stopped_early = True
            break

    stats.costo_usd  = get_session_cost()
    stats.tiempo_seg = time.time() - t_start

    logger.info(
        f"Pipeline completado | procesados={stats.procesados}/{stats.total} | "
        f"emails={stats.con_email} | costo=${stats.costo_usd:.4f} | "
        f"tiempo={stats.tiempo_seg:.1f}s | stopped_early={stats.stopped_early}"
    )

    return results, stats
