"""
Fase 7 -- Sistema de Checkpoints

Guarda el progreso del pipeline en un JSON por run.
Si el proceso se interrumpe (error, Ctrl+C, timeout), el siguiente
run puede reanudar desde donde quedo, saltando los leads ya procesados.

Archivo de checkpoint: output/checkpoints/<run_id>.json

Estructura del checkpoint:
{
  "run_id":            "20260219_1430_dentistas",
  "keyword":           "Dentistas",
  "location":          "Madrid",
  "started_at":        "2026-02-19T14:30:00",
  "updated_at":        "2026-02-19T14:31:22",
  "total_raw":         50,
  "processed_count":   23,
  "processed_hashes":  ["abc123", "def456", ...],
  "results_filepath":  "output/results/20260219_1430_dentistas.json"
}

Uso:
    from src.checkpoint import CheckpointManager

    cp = CheckpointManager(run_id, keyword, location)
    cp.start(total_raw=50)

    # Tras procesar cada lead:
    cp.record(lead_hash, leads_count=len(results))

    # Para reanudar:
    cp = CheckpointManager.load(run_id)
    pending = cp.filter_pending(raw_leads, key="nombre_comercial")
"""

import hashlib
import json
import logging
import os
from datetime import datetime

logger = logging.getLogger(__name__)

_CHECKPOINTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "output", "checkpoints"
)


def _lead_hash(raw_lead: dict) -> str:
    """
    Genera un hash MD5 identificador para un lead crudo (raw dict de Fase 1).
    Usa nombre_comercial + direccion, igual que maps_extractor._deduplicate.
    """
    nombre    = (raw_lead.get("nombre_comercial") or raw_lead.get("nombre_legal") or "").lower()
    direccion = (raw_lead.get("direccion") or "").lower()
    return hashlib.md5(f"{nombre}|{direccion}".encode()).hexdigest()


class CheckpointManager:
    """
    Gestiona el estado persistente de un run del pipeline.

    Permite:
      - Guardar el progreso lead a lead.
      - Filtrar los leads pendientes al reanudar.
      - Consultar si un run previo existe.
    """

    def __init__(self, run_id: str, keyword: str = "", location: str = ""):
        self.run_id            = run_id
        self.keyword           = keyword
        self.location          = location
        self.started_at        = datetime.now().isoformat()
        self.updated_at        = self.started_at
        self.total_raw         = 0
        self.processed_count   = 0
        self.processed_hashes: set[str] = set()
        self.results_filepath  = ""
        self._path             = self._checkpoint_path(run_id)

    # ── Paths ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _checkpoint_path(run_id: str) -> str:
        return os.path.join(_CHECKPOINTS_DIR, f"{run_id}.json")

    @staticmethod
    def list_available() -> list[str]:
        """Retorna lista de run_ids con checkpoint guardado."""
        if not os.path.exists(_CHECKPOINTS_DIR):
            return []
        return [
            f.replace(".json", "")
            for f in os.listdir(_CHECKPOINTS_DIR)
            if f.endswith(".json")
        ]

    # ── Ciclo de vida ─────────────────────────────────────────────────────────

    def start(self, total_raw: int) -> None:
        """Inicializa el checkpoint al comenzar un run nuevo."""
        self.total_raw   = total_raw
        self.started_at  = datetime.now().isoformat()
        self._save()
        logger.info(f"Checkpoint iniciado: run_id={self.run_id} | total={total_raw}")

    def record(self, raw_lead: dict, results_count: int = 0) -> None:
        """
        Registra un lead como procesado.

        Args:
            raw_lead:      Dict del lead ya procesado (de Fase 1).
            results_count: Numero actual de leads en results list.
        """
        h = _lead_hash(raw_lead)
        self.processed_hashes.add(h)
        self.processed_count = results_count
        self.updated_at      = datetime.now().isoformat()
        self._save()

    def set_results_path(self, filepath: str) -> None:
        """Guarda la ruta del archivo de resultados generado."""
        self.results_filepath = filepath
        self._save()

    def is_processed(self, raw_lead: dict) -> bool:
        """Retorna True si este lead ya fue procesado en un run anterior."""
        return _lead_hash(raw_lead) in self.processed_hashes

    def filter_pending(self, raw_leads: list[dict]) -> list[dict]:
        """
        Filtra la lista de leads, retornando solo los no procesados aun.

        Args:
            raw_leads: Lista completa de leads de Fase 1.

        Returns:
            Sublista con los leads que no tienen hash en processed_hashes.
        """
        pending = [r for r in raw_leads if not self.is_processed(r)]
        skipped = len(raw_leads) - len(pending)
        if skipped > 0:
            logger.info(
                f"Checkpoint: saltando {skipped} leads ya procesados, "
                f"{len(pending)} pendientes"
            )
        return pending

    def complete(self) -> None:
        """Marca el checkpoint como completado y lo elimina."""
        if os.path.exists(self._path):
            os.remove(self._path)
            logger.info(f"Checkpoint completado y eliminado: {self._path}")

    # ── Persistencia ──────────────────────────────────────────────────────────

    def _save(self) -> None:
        """Guarda el estado actual en disco."""
        os.makedirs(_CHECKPOINTS_DIR, exist_ok=True)
        data = {
            "run_id":           self.run_id,
            "keyword":          self.keyword,
            "location":         self.location,
            "started_at":       self.started_at,
            "updated_at":       self.updated_at,
            "total_raw":        self.total_raw,
            "processed_count":  self.processed_count,
            "processed_hashes": list(self.processed_hashes),
            "results_filepath": self.results_filepath,
        }
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        logger.debug(f"Checkpoint guardado: {self.processed_count}/{self.total_raw}")

    @classmethod
    def load(cls, run_id: str) -> "CheckpointManager":
        """
        Carga un checkpoint previo desde disco.

        Args:
            run_id: Identificador del run a reanudar.

        Returns:
            CheckpointManager con el estado del run interrumpido.

        Raises:
            FileNotFoundError: Si no existe checkpoint para ese run_id.
        """
        path = cls._checkpoint_path(run_id)
        if not os.path.exists(path):
            raise FileNotFoundError(
                f"No se encontro checkpoint para run_id='{run_id}'. "
                f"Checkpoints disponibles: {cls.list_available()}"
            )

        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        cp = cls(
            run_id   = data["run_id"],
            keyword  = data.get("keyword", ""),
            location = data.get("location", ""),
        )
        cp.started_at        = data.get("started_at", "")
        cp.updated_at        = data.get("updated_at", "")
        cp.total_raw         = data.get("total_raw", 0)
        cp.processed_count   = data.get("processed_count", 0)
        cp.processed_hashes  = set(data.get("processed_hashes", []))
        cp.results_filepath  = data.get("results_filepath", "")

        logger.info(
            f"Checkpoint cargado: run_id={run_id} | "
            f"procesados={cp.processed_count}/{cp.total_raw} | "
            f"pendientes={cp.total_raw - cp.processed_count}"
        )
        return cp
