"""
Fase 6 -- Exportador de Resultados

Guarda los leads procesados en tres destinos:
  - CSV local   (output/results/)
  - JSON local  (output/results/)
  - Google Sheets (fila por fila, en tiempo real, opcional)

Uso:
    from src.exporter import save_csv, save_json, sync_lead_to_sheets

    # Guardar batch completo
    save_csv(leads, "output/results/run.csv")
    save_json(leads, "output/results/run.json")

    # Exportar fila en tiempo real (dentro del pipeline)
    sync_lead_to_sheets(lead, spreadsheet_id="abc123")
"""

import csv
import json
import logging
import os
from datetime import datetime

from schemas.lead import LeadSchema

logger = logging.getLogger(__name__)

# Carpeta de salida por defecto
_OUTPUT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "output", "results"
)


def _ensure_dir(filepath: str) -> None:
    """Crea los directorios padre del filepath si no existen."""
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)


def _auto_filepath(extension: str, prefix: str = "leads") -> str:
    """Genera una ruta automatica con timestamp en la carpeta de resultados."""
    os.makedirs(_OUTPUT_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(_OUTPUT_DIR, f"{ts}_{prefix}.{extension}")


# ── CSV ───────────────────────────────────────────────────────────────────────

def save_csv(leads: list[LeadSchema], filepath: str | None = None) -> str:
    """
    Guarda la lista de leads en un archivo CSV plano.

    Las listas (servicios, tecnologias, etc.) se aplanan con ' | '.

    Args:
        leads:    Lista de LeadSchema a exportar.
        filepath: Ruta destino. Si None, se genera automaticamente.

    Returns:
        Ruta del archivo guardado.
    """
    if not filepath:
        filepath = _auto_filepath("csv")

    _ensure_dir(filepath)

    if not leads:
        logger.warning("save_csv: lista de leads vacia, archivo no generado")
        return filepath

    rows = [lead.to_export_dict() for lead in leads]
    headers = list(rows[0].keys())

    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"CSV guardado: {filepath} ({len(leads)} leads)")
    print(f"[Export] CSV guardado: {filepath}")
    return filepath


# ── JSON ──────────────────────────────────────────────────────────────────────

def save_json(leads: list[LeadSchema], filepath: str | None = None) -> str:
    """
    Guarda la lista de leads en un archivo JSON con estructura completa.

    Las listas se mantienen como arrays (no se aplanan).

    Args:
        leads:    Lista de LeadSchema a exportar.
        filepath: Ruta destino. Si None, se genera automaticamente.

    Returns:
        Ruta del archivo guardado.
    """
    if not filepath:
        filepath = _auto_filepath("json")

    _ensure_dir(filepath)

    data = [lead.model_dump() for lead in leads]

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    logger.info(f"JSON guardado: {filepath} ({len(leads)} leads)")
    print(f"[Export] JSON guardado: {filepath}")
    return filepath


# ── Google Sheets ─────────────────────────────────────────────────────────────

def _get_sheets_client():
    """
    Retorna un cliente gspread autenticado con service account.

    Raises:
        ImportError: Si gspread / google-auth no estan instalados.
        ValueError:  Si GOOGLE_SERVICE_ACCOUNT_JSON no esta configurado.
        FileNotFoundError: Si el archivo de credenciales no existe.
    """
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as e:
        raise ImportError(
            "gspread o google-auth no instalados. "
            "Ejecuta: pip install gspread google-auth"
        ) from e

    from config import settings

    if not settings.GOOGLE_SERVICE_ACCOUNT_JSON:
        raise ValueError(
            "GOOGLE_SERVICE_ACCOUNT_JSON no configurado en .env. "
            "Agrega la ruta al archivo JSON del service account."
        )

    if not os.path.exists(settings.GOOGLE_SERVICE_ACCOUNT_JSON):
        raise FileNotFoundError(
            f"Archivo de credenciales no encontrado: "
            f"{settings.GOOGLE_SERVICE_ACCOUNT_JSON}"
        )

    scopes = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive",
    ]

    creds = Credentials.from_service_account_file(
        settings.GOOGLE_SERVICE_ACCOUNT_JSON,
        scopes=scopes,
    )
    return gspread.authorize(creds)


def setup_sheets_header(
    spreadsheet_id: str,
    worksheet_name: str = "Leads",
) -> None:
    """
    Inicializa la hoja de Google Sheets con la fila de encabezados.

    Si la hoja no existe la crea. Si ya existe la limpia antes de escribir headers.
    Llama a esta funcion UNA VEZ al inicio de cada run.

    Args:
        spreadsheet_id: ID del spreadsheet (parte de la URL de Sheets).
        worksheet_name: Nombre de la hoja dentro del spreadsheet.
    """
    client = _get_sheets_client()
    sh = client.open_by_key(spreadsheet_id)

    try:
        ws = sh.worksheet(worksheet_name)
        logger.debug(f"Sheets: hoja '{worksheet_name}' encontrada")
    except Exception:
        ws = sh.add_worksheet(title=worksheet_name, rows=5000, cols=50)
        logger.debug(f"Sheets: hoja '{worksheet_name}' creada")

    headers = list(LeadSchema().to_export_dict().keys())
    ws.clear()
    ws.append_row(headers, value_input_option="USER_ENTERED")
    logger.info(f"Sheets: encabezados escritos en '{worksheet_name}' ({len(headers)} columnas)")


def sync_lead_to_sheets(
    lead: LeadSchema,
    spreadsheet_id: str,
    worksheet_name: str = "Leads",
) -> bool:
    """
    Agrega una fila al final de la hoja con los datos del lead.

    Diseñado para ser llamado en tiempo real, dentro del callback
    `on_lead_done` del pipeline.

    Args:
        lead:             LeadSchema a exportar.
        spreadsheet_id:   ID del spreadsheet de Google Sheets.
        worksheet_name:   Nombre de la hoja dentro del spreadsheet.

    Returns:
        True si la fila se escribio correctamente, False si fallo.
    """
    try:
        client = _get_sheets_client()
        sh = client.open_by_key(spreadsheet_id)
        ws = sh.worksheet(worksheet_name)
        row = list(lead.to_export_dict().values())
        ws.append_row(row, value_input_option="USER_ENTERED")
        logger.debug(f"Sheets: fila escrita para '{lead.nombre_comercial}'")
        return True
    except Exception as e:
        logger.warning(f"sync_lead_to_sheets: fallo para '{lead.nombre_comercial}': {e}")
        return False
