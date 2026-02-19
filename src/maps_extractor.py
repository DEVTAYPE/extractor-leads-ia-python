"""
Fase 1 — Extractor de Google Maps via Apify
Actor usado: compass/crawler-google-places

Uso:
    from src.maps_extractor import extract_maps_leads
    leads = extract_maps_leads("Dentistas", "Madrid", max_results=20)
"""

import json
import hashlib
import time
import logging
from datetime import datetime
from pathlib import Path

import httpx

from config import settings

logger = logging.getLogger(__name__)

# ── Constantes ────────────────────────────────────────────────────────────────

APIFY_BASE = "https://api.apify.com/v2"
ACTOR_ID   = "compass~crawler-google-places"

# Campos del actor que nos importan → nombre interno
_FIELD_MAP = {
    "title":         "nombre",
    "address":       "direccion",
    "city":          "ciudad",
    "postalCode":    "codigo_postal",
    "phone":         "telefono",
    "website":       "sitio_web",
    "totalScore":    "calificacion",
    "reviewsCount":  "num_resenas",
    "categoryName":  "categoria",
    "lat":           "latitud",
    "lng":           "longitud",
    "url":           "url_maps",
}


# ── Funciones internas ────────────────────────────────────────────────────────

def _build_lead_hash(nombre: str, direccion: str) -> str:
    """Hash deterministico para detectar duplicados (nombre + direccion)."""
    raw = f"{nombre.strip().lower()}|{direccion.strip().lower()}"
    return hashlib.md5(raw.encode()).hexdigest()


def _parse_item(raw: dict) -> dict:
    """Convierte un item crudo de Apify a la estructura interna estandar."""
    lead = {}
    for apify_key, internal_key in _FIELD_MAP.items():
        lead[internal_key] = raw.get(apify_key)

    # Campo calculado: hash para deduplicacion
    nombre    = lead.get("nombre") or ""
    direccion = lead.get("direccion") or ""
    lead["_hash"] = _build_lead_hash(nombre, direccion)

    return lead


def _deduplicate(leads: list[dict]) -> tuple[list[dict], int]:
    """Filtra duplicados por hash. Retorna (leads_unicos, num_duplicados)."""
    seen   = set()
    unique = []
    for lead in leads:
        h = lead["_hash"]
        if h not in seen:
            seen.add(h)
            unique.append(lead)
    duplicates = len(leads) - len(unique)
    return unique, duplicates


def _save_raw(leads: list[dict], keyword: str, location: str) -> Path:
    """Guarda los resultados crudos en /output/raw/ con timestamp."""
    output_dir = Path("output/raw")
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug      = f"{keyword.replace(' ', '-')}_{location.replace(' ', '-')}".lower()
    filepath  = output_dir / f"{timestamp}_{slug}.json"

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(leads, f, ensure_ascii=False, indent=2)

    return filepath


# ── Cliente Apify ─────────────────────────────────────────────────────────────

def _start_actor_run(keyword: str, location: str, max_results: int) -> str:
    """Inicia el actor de Apify y retorna el runId."""
    url = f"{APIFY_BASE}/acts/{ACTOR_ID}/runs"
    params = {"token": settings.APIFY_API_TOKEN}
    payload = {
        "searchStringsArray": [keyword],
        "locationQuery": location,
        "maxCrawledPlacesPerSearch": max_results,
        "language": "es",
        "includeWebResults": False,
    }

    response = httpx.post(url, params=params, json=payload, timeout=30)
    response.raise_for_status()

    run_id = response.json()["data"]["id"]
    logger.info(f"Actor run iniciado: {run_id}")
    return run_id


def _wait_for_run(run_id: str, poll_interval: int = 5, max_wait: int = 300) -> str:
    """Espera a que el run termine. Retorna el datasetId."""
    url        = f"{APIFY_BASE}/actor-runs/{run_id}"
    params     = {"token": settings.APIFY_API_TOKEN}
    elapsed    = 0

    while elapsed < max_wait:
        response = httpx.get(url, params=params, timeout=15)
        response.raise_for_status()

        data   = response.json()["data"]
        status = data["status"]

        if status == "SUCCEEDED":
            dataset_id = data["defaultDatasetId"]
            logger.info(f"Run completado. Dataset: {dataset_id}")
            return dataset_id

        if status in ("FAILED", "ABORTED", "TIMED-OUT"):
            raise RuntimeError(f"Actor run termino con estado: {status}")

        logger.debug(f"Estado del run: {status} — esperando {poll_interval}s...")
        time.sleep(poll_interval)
        elapsed += poll_interval

    raise TimeoutError(f"El actor no completo en {max_wait}s")


def _fetch_dataset(dataset_id: str) -> list[dict]:
    """Descarga los items del dataset de Apify."""
    url    = f"{APIFY_BASE}/datasets/{dataset_id}/items"
    params = {"token": settings.APIFY_API_TOKEN, "format": "json"}

    response = httpx.get(url, params=params, timeout=60)
    response.raise_for_status()

    items = response.json()
    logger.info(f"Items descargados del dataset: {len(items)}")
    return items


# ── Funcion principal ─────────────────────────────────────────────────────────

def extract_maps_leads(
    keyword: str,
    location: str,
    max_results: int = 20,
    save_raw: bool = True,
) -> list[dict]:
    """
    Extrae listados de Google Maps usando Apify y retorna leads normalizados.

    Args:
        keyword:     Termino de busqueda, ej: "Dentistas"
        location:    Ubicacion, ej: "Madrid"
        max_results: Maximo de resultados a extraer
        save_raw:    Si True, guarda el JSON crudo en /output/raw/

    Returns:
        Lista de dicts con los campos estandar del negocio (sin duplicados)
    """
    logger.info(f"Iniciando extraccion: '{keyword}' en '{location}' (max={max_results})")

    # 1. Iniciar run en Apify
    run_id = _start_actor_run(keyword, location, max_results)

    # 2. Esperar que termine
    dataset_id = _wait_for_run(run_id)

    # 3. Descargar resultados crudos
    raw_items = _fetch_dataset(dataset_id)

    # 4. Parsear a estructura interna
    leads = [_parse_item(item) for item in raw_items]

    # 5. Deduplicar
    leads, num_dupes = _deduplicate(leads)

    logger.info(f"Resultado: {len(leads)} leads unicos | {num_dupes} duplicados filtrados")
    print(f"  Extraidos: {len(leads) + num_dupes} | Unicos: {len(leads)} | Duplicados: {num_dupes}")

    # 6. Guardar raw JSON
    if save_raw and leads:
        path = _save_raw(leads, keyword, location)
        logger.info(f"Raw guardado en: {path}")
        print(f"  Raw guardado en: {path}")

    return leads
