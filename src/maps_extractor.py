"""
Fase 1 — Extractor de Google Maps via Apify
Actor usado: compass/crawler-google-places

Uso:
    from src.maps_extractor import extract_maps_leads
    leads = extract_maps_leads("Dentistas", "Madrid", max_results=20)
"""

import json
import hashlib
import math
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
    "title":         "nombre_comercial",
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
    nombre    = lead.get("nombre_comercial") or ""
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

def _circle_to_polygon(lat: float, lng: float, radius_km: float, num_points: int = 32) -> dict:
    """
    Convierte un circulo (centro + radio) en un GeoJSON Polygon.

    El actor compass/crawler-google-places acepta customGeolocation en formato
    GeoJSON (Polygon/MultiPolygon), no un circulo nativo. Esta funcion aproxima
    el circulo como un poligono regular de N lados.

    Args:
        lat:        Latitud del centro.
        lng:        Longitud del centro.
        radius_km:  Radio en kilometros.
        num_points: Numero de vertices del poligono (mas = mas preciso, default 32).

    Returns:
        Dict en formato GeoJSON Polygon listo para customGeolocation.
    """
    coords = []
    for i in range(num_points):
        angle_rad = math.radians(360.0 * i / num_points)
        # 1 grado de latitud ≈ 111.32 km (constante)
        # 1 grado de longitud ≈ 111.32 * cos(lat) km
        delta_lat = (radius_km / 111.32) * math.cos(angle_rad)
        delta_lng = (radius_km / (111.32 * math.cos(math.radians(lat)))) * math.sin(angle_rad)
        coords.append([round(lng + delta_lng, 6), round(lat + delta_lat, 6)])
    coords.append(coords[0])  # cerrar el poligono

    return {
        "type": "Polygon",
        "coordinates": [coords],
    }


def _start_actor_run(
    keyword: str,
    location: str,
    max_results: int,
    lat: float | None = None,
    lng: float | None = None,
    radius_km: float | None = None,
) -> str:
    """Inicia el actor de Apify y retorna el runId.

    Si lat/lng/radius_km estan presentes usa customGeolocation (modo coordenadas).
    Si no, usa locationQuery (modo texto/ciudad).
    """
    url    = f"{APIFY_BASE}/acts/{ACTOR_ID}/runs"
    params = {"token": settings.APIFY_API_TOKEN}

    payload: dict = {
        "searchStringsArray":        [keyword],
        "maxCrawledPlacesPerSearch": max_results,
        "language":                  "es",
        "includeWebResults":         False,
    }

    if lat is not None and lng is not None:
        payload["customGeolocation"] = _circle_to_polygon(lat, lng, radius_km or 1.0)
        logger.info(f"Modo coordenadas: ({lat}, {lng}) radio={radius_km}km (poligono de 32 puntos)")
    else:
        payload["locationQuery"] = location
        logger.info(f"Modo texto: '{location}'")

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
    location: str = "",
    max_results: int = 20,
    save_raw: bool = True,
    lat: float | None = None,
    lng: float | None = None,
    radius_km: float | None = None,
) -> list[dict]:
    """
    Extrae listados de Google Maps usando Apify y retorna leads normalizados.

    Modos de ubicacion (usar uno de los dos):
      - Modo texto:       pasar location="Madrid"  (original)
      - Modo coordenadas: pasar lat=-12.09, lng=-77.04, radius_km=1.5

    Args:
        keyword:     Termino de busqueda, ej: "Dentistas"
        location:    Ubicacion en texto, ej: "Madrid" (ignorado si hay lat/lng)
        max_results: Maximo de resultados a extraer
        save_raw:    Si True, guarda el JSON crudo en /output/raw/
        lat:         Latitud del centro (modo coordenadas)
        lng:         Longitud del centro (modo coordenadas)
        radius_km:   Radio de busqueda en km (modo coordenadas, default 1.0)

    Returns:
        Lista de dicts con los campos estandar del negocio (sin duplicados)
    """
    if lat is not None and lng is not None:
        location_display = f"coords({lat},{lng}) r={radius_km or 1.0}km"
    else:
        location_display = location

    logger.info(f"Iniciando extraccion: '{keyword}' en '{location_display}' (max={max_results})")

    # 1. Iniciar run en Apify
    run_id = _start_actor_run(keyword, location, max_results, lat=lat, lng=lng, radius_km=radius_km)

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
        path = _save_raw(leads, keyword, location_display)
        logger.info(f"Raw guardado en: {path}")
        print(f"  Raw guardado en: {path}")

    return leads
