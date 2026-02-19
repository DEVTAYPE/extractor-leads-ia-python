import os
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# LLM Provider — Cambio de modelo
# ============================================================
# Para cambiar de proveedor tienes dos opciones:
#
# Opcion A (recomendada): edita LLM_PROVIDER en tu archivo .env
#   LLM_PROVIDER=openai      → usa GPT-4o-mini
#   LLM_PROVIDER=anthropic   → usa Claude 3 Haiku
#
# Opcion B: comenta/descomenta las lineas de import al final de este bloque
# ============================================================

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")  # default: openai

# Modelos por defecto por proveedor (si no se define LLM_MODEL en .env)
_DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-haiku-20240307",
}

LLM_MODEL = os.getenv("LLM_MODEL", _DEFAULT_MODELS.get(LLM_PROVIDER, "gpt-4o-mini"))

# --- Claves de API ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# --- Apify ---
APIFY_API_TOKEN = os.getenv("APIFY_API_TOKEN", "")

# --- Google Sheets ---
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
GOOGLE_SPREADSHEET_ID = os.getenv("GOOGLE_SPREADSHEET_ID", "")

# --- Proxies ---
PROXY_URL = os.getenv("PROXY_URL", None)

# --- Control de costos ---
MAX_COST_PER_RUN_USD = float(os.getenv("MAX_COST_PER_RUN_USD", "5.00"))

# --- Concurrencia ---
MAX_CONCURRENT_REQUESTS = int(os.getenv("MAX_CONCURRENT_REQUESTS", "10"))
MAX_REQUESTS_PER_SECOND = int(os.getenv("MAX_REQUESTS_PER_SECOND", "3"))


def get_active_provider_key() -> str:
    """Retorna la API key del proveedor activo segun LLM_PROVIDER."""
    if LLM_PROVIDER == "anthropic":
        return ANTHROPIC_API_KEY
    return OPENAI_API_KEY
