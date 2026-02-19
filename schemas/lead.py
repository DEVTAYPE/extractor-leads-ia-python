"""
Schema Pydantic — Los 36 campos del lead enriquecido.

Todos los campos son Optional: si la IA no encuentra el dato, queda como None.
Pydantic valida tipos y rechaza alucinaciones de formato.
"""

from typing import Optional, List
from pydantic import BaseModel, field_validator


class LeadSchema(BaseModel):

    # ── Identidad ─────────────────────────────────────────────────────────────
    nombre_legal:       Optional[str]   = None
    nombre_comercial:   Optional[str]   = None
    categoria:          Optional[str]   = None
    calificacion:       Optional[float] = None
    num_resenas:        Optional[int]   = None

    # ── Ubicacion ─────────────────────────────────────────────────────────────
    direccion:          Optional[str]   = None
    ciudad:             Optional[str]   = None
    codigo_postal:      Optional[str]   = None
    latitud:            Optional[float] = None
    longitud:           Optional[float] = None

    # ── Contacto Directo ──────────────────────────────────────────────────────
    email_general:             Optional[str] = None
    email_personal:            Optional[str] = None
    telefono:                  Optional[str] = None
    url_formulario_contacto:   Optional[str] = None

    # ── Personas Clave ────────────────────────────────────────────────────────
    nombre_dueno:       Optional[str]        = None
    cargo_dueno:        Optional[str]        = None
    linkedin_dueno:     Optional[str]        = None
    perfiles_equipo:    Optional[List[str]]  = None

    # ── Presencia Social ──────────────────────────────────────────────────────
    facebook:           Optional[str] = None
    instagram:          Optional[str] = None
    linkedin_empresa:   Optional[str] = None
    tiktok:             Optional[str] = None
    youtube:            Optional[str] = None

    # ── Operacion ─────────────────────────────────────────────────────────────
    horarios:               Optional[str]       = None
    servicios:              Optional[List[str]]  = None
    tecnologias_detectadas: Optional[List[str]]  = None

    # ── Metadatos del pipeline (no vienen de la IA) ───────────────────────────
    sitio_web:          Optional[str] = None   # viene de Fase 1 (Maps)
    url_maps:           Optional[str] = None   # viene de Fase 1 (Maps)
    _hash:              Optional[str] = None   # viene de Fase 1 (deduplicacion)

    # ── Campos Premium (Fase 5) ───────────────────────────────────────────────
    email_status:       Optional[str]   = None   # "verified" | "risky" | "invalid"
    lead_score:         Optional[int]   = None   # 1-100
    icebreaker:         Optional[str]   = None   # primera linea del email de ventas

    # ── Validadores ───────────────────────────────────────────────────────────

    @field_validator("calificacion", mode="before")
    @classmethod
    def clamp_calificacion(cls, v):
        """La calificacion debe estar entre 0 y 5."""
        if v is None:
            return None
        try:
            v = float(v)
            return round(max(0.0, min(5.0, v)), 1)
        except (TypeError, ValueError):
            return None

    @field_validator("num_resenas", "lead_score", mode="before")
    @classmethod
    def coerce_int(cls, v):
        """Convierte strings numericos a int, descarta el resto."""
        if v is None:
            return None
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    @field_validator("email_general", "email_personal", mode="before")
    @classmethod
    def validate_email_format(cls, v):
        """Descarta valores que claramente no son emails."""
        if v is None:
            return None
        if isinstance(v, str) and "@" in v and "." in v.split("@")[-1]:
            return v.strip().lower()
        return None

    @field_validator("perfiles_equipo", "servicios", "tecnologias_detectadas", mode="before")
    @classmethod
    def ensure_list(cls, v):
        """Si la IA devuelve un string en vez de lista, lo convierte."""
        if v is None:
            return None
        if isinstance(v, str):
            return [v] if v.strip() else None
        if isinstance(v, list):
            return [str(i) for i in v if i] or None
        return None

    def to_export_dict(self) -> dict:
        """
        Convierte el schema a dict plano para exportar a CSV / Google Sheets.
        Las listas se unen con ' | '.
        """
        data = self.model_dump()
        for key, value in data.items():
            if isinstance(value, list):
                data[key] = " | ".join(value) if value else None
        return data
