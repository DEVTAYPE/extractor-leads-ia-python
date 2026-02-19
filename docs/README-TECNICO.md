# README Tecnico — LocalNexus Intelligence Pipeline

> Internals, personalizacion, extension y referencia de configuracion.

---

## Indice

1. [Arquitectura interna](#1-arquitectura-interna)
2. [Motor de IA](#2-motor-de-ia)
3. [Personalizar prompts por nicho](#3-personalizar-prompts-por-nicho)
4. [Agregar un nuevo proveedor LLM](#4-agregar-un-nuevo-proveedor-llm)
5. [Schema de lead: agregar o quitar campos](#5-schema-de-lead-agregar-o-quitar-campos)
6. [Ajustar pesos del scorer](#6-ajustar-pesos-del-scorer)
7. [Variables de entorno](#7-variables-de-entorno)
8. [Control de costos](#8-control-de-costos)
9. [Extender el enricher](#9-extender-el-enricher)

---

## 1. Arquitectura interna

```
main.py  (CLI Typer)
   |
   |-- setup_logging()          src/logger_setup.py
   |-- CheckpointManager        src/checkpoint.py
   |
   |-- extract_maps_leads()     src/maps_extractor.py   [Fase 1 - Apify API]
   |
   `-- run_pipeline()           src/pipeline.py
          |
          |-- asyncio.gather()  [Fase 2 - crawl PARALELO con Semaphore]
          |      |
          |      `-- crawl_business_site()   src/web_crawler.py
          |
          `-- loop secuencial   [Fases 3-5 - un lead a la vez, controla costo]
                 |
                 |-- extract_lead_data()     src/ai_extractor.py   [Fase 3]
                 |      `-- BaseLLMProvider.extract()
                 |             |-- OpenAIProvider   src/providers/openai_provider.py
                 |             `-- AnthropicProvider src/providers/anthropic_provider.py
                 |
                 |-- enrich_lead()           src/enricher.py       [Fase 4]
                 |      |-- search_duckduckgo()
                 |      `-- _extract_single_field()  -> BaseLLMProvider
                 |
                 |-- verify_email()          src/email_validator.py [Fase 5]
                 |-- score_lead()            src/lead_scorer.py     [Fase 5]
                 |-- generate_icebreaker()   src/icebreaker.py      [Fase 5]
                 |
                 |-- checkpoint.record()     [Fase 7 - guarda progreso]
                 `-- on_lead_done()          -> sync_lead_to_sheets() [Fase 6]

   |-- save_csv() / save_json() src/exporter.py         [Fase 6]
   `-- checkpoint.complete()    [Fase 7 - borra .json si no stopped_early]
```

### Por que el crawl es paralelo y las fases 3-5 son secuenciales

El crawl (Fase 2) es I/O puro: solo espera respuestas HTTP. Correr 10 crawls en
paralelo no aumenta el costo, solo reduce el tiempo de espera.

Las Fases 3-5 llaman a la API de IA, que cobra por token. Procesarlas en
paralelo podria disparar el costo antes de que el limite `MAX_COST_PER_RUN_USD`
lo detecte. El loop secuencial permite verificar el costo acumulado despues de
cada lead y detener el pipeline exactamente cuando se cruza el limite.

---

## 2. Motor de IA

### Abstraccion de proveedor

Todos los modulos que usan IA (`ai_extractor`, `enricher`, `icebreaker`) llaman
a `get_provider()` de `src/ai_extractor.py`, que devuelve una instancia del
proveedor activo segun `settings.LLM_PROVIDER`.

```python
# src/ai_extractor.py (simplificado)
def get_provider() -> BaseLLMProvider:
    if settings.LLM_PROVIDER == "anthropic":
        return AnthropicProvider(settings.ANTHROPIC_API_KEY, settings.LLM_MODEL)
    return OpenAIProvider(settings.OPENAI_API_KEY, settings.LLM_MODEL)
```

La interfaz `BaseLLMProvider` tiene dos metodos obligatorios:

```python
class BaseLLMProvider:
    def extract(self, system_prompt: str, user_prompt: str) -> dict:
        """Llama al LLM y devuelve el JSON parseado como dict."""
        ...

    def get_last_cost_usd(self) -> float:
        """Retorna el costo de la ultima llamada en USD."""
        ...
```

### Flujo de una extraccion

```
1. build_user_prompt(text)          config/prompts.py
      -> trunca texto a 6000 chars
      -> inserta en EXTRACTION_USER_TEMPLATE

2. provider.extract(system, user)
      -> llama a la API (OpenAI o Anthropic)
      -> recibe texto JSON
      -> json.loads() -> dict

3. LeadSchema(**raw_dict)           schemas/lead.py
      -> Pydantic valida y normaliza
      -> emails sin @ quedan None
      -> listas como string se convierten a [str]

4. Costo registrado en _session_cost (variable modulo)
      -> get_session_cost() lo lee en pipeline.py
```

### Tracking de costo de sesion

```python
# src/ai_extractor.py
_session_cost: float = 0.0

def reset_session_cost() -> None:
    global _session_cost
    _session_cost = 0.0

def get_session_cost() -> float:
    return _session_cost
```

Cada vez que `provider.extract()` completa, el proveedor acumula
`provider.get_last_cost_usd()` en `_session_cost`.

---

## 3. Personalizar prompts por nicho

Todos los prompts viven en `config/prompts.py`. Son strings editables sin tocar
codigo de extraccion.

### Prompt de extraccion principal

```python
# config/prompts.py

EXTRACTION_SYSTEM = """\
Eres un extractor de datos estructurados para un CRM de ventas B2B local.
Se te dara texto extraido del sitio web de un negocio.
Tu unica tarea es extraer los datos solicitados y devolverlos como JSON valido.
...
"""

EXTRACTION_USER_TEMPLATE = """\
Extrae los datos del siguiente texto del sitio web de un negocio...
{
  "nombre_legal": null,
  "email_general": null,
  ...
}
TEXTO DEL SITIO WEB:
---
{text}
---
"""
```

### Ejemplo: adaptar para despachos de abogados

Agregar instrucciones especificas en `EXTRACTION_SYSTEM`:

```python
EXTRACTION_SYSTEM = """\
Eres un extractor de datos para un CRM de captacion de clientes para despachos
de abogados. Los negocios son bufetes, despachos y asesorias legales.

Para "categoria" usa siempre una de: Derecho Laboral, Derecho Mercantil,
Derecho Penal, Derecho de Familia, Derecho Civil, Derecho Fiscal, General.

Para "nombre_dueno" busca el socio fundador o socio principal.
Para "servicios" extrae las especialidades legales (max 8).
...
"""
```

### Ejemplo: adaptar para restaurantes

```python
EXTRACTION_SYSTEM = """\
Eres un extractor de datos para un CRM de restaurantes y hosteleria.

Para "categoria" usa: Restaurante, Bar, Cafeteria, Pizzeria, Hamburgueseria,
Sushi, Tapas, Cocina de Fusion, Fast Food, u otra descripcion precisa.

Para "servicios" extrae: delivery, terraza, eventos, menu del dia, etc.
Para "horarios" prioriza el horario de apertura al publico.
...
"""
```

### Personalizar el prompt de icebreaker por industria

```python
# config/prompts.py

ICEBREAKER_SYSTEM = """\
Eres un experto en copywriting B2B para el sector legal.
Tu tarea es escribir la PRIMERA LINEA de un email de prospeccion para
despachos de abogados. Menciona algo especifico: una especialidad, un logro
visible en su web, o el numero de casos ganados si esta disponible.
...
"""
```

### Limite de caracteres del texto

`build_user_prompt()` trunca el texto a 6000 caracteres antes de enviarlo al
modelo. Si tus negocios tienen webs muy ricas en contenido y quieres mas
precision, ajusta ese limite:

```python
def build_user_prompt(text: str) -> str:
    truncated = text[:8000]   # aumentar si el modelo lo permite
    return EXTRACTION_USER_TEMPLATE.format(text=truncated)
```

Ten en cuenta que mas tokens = mas costo por extraccion.

---

## 4. Agregar un nuevo proveedor LLM

Ejemplo: agregar soporte para Google Gemini.

### Paso 1 — Crear el proveedor

```python
# src/providers/gemini_provider.py

import google.generativeai as genai
import json
from src.providers.base import BaseLLMProvider

class GeminiProvider(BaseLLMProvider):

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash"):
        genai.configure(api_key=api_key)
        self.model_name = model
        self._last_cost = 0.0

    def extract(self, system_prompt: str, user_prompt: str) -> dict:
        model = genai.GenerativeModel(
            model_name=self.model_name,
            system_instruction=system_prompt,
        )
        response = model.generate_content(user_prompt)
        text = response.text.strip()

        # Calcular costo aproximado (ajustar segun precios de Gemini)
        tokens = response.usage_metadata.total_token_count
        self._last_cost = tokens * 0.000000075  # $0.075 / 1M tokens (flash)

        return json.loads(text)

    def get_last_cost_usd(self) -> float:
        return self._last_cost
```

### Paso 2 — Registrar en el selector de proveedor

```python
# src/ai_extractor.py

from config import settings
from src.providers.openai_provider    import OpenAIProvider
from src.providers.anthropic_provider import AnthropicProvider
from src.providers.gemini_provider    import GeminiProvider   # agregar

def get_provider():
    if settings.LLM_PROVIDER == "anthropic":
        return AnthropicProvider(settings.ANTHROPIC_API_KEY, settings.LLM_MODEL)
    if settings.LLM_PROVIDER == "gemini":                      # agregar
        return GeminiProvider(settings.GEMINI_API_KEY, settings.LLM_MODEL)
    return OpenAIProvider(settings.OPENAI_API_KEY, settings.LLM_MODEL)
```

### Paso 3 — Agregar la API key a settings

```python
# config/settings.py
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

_DEFAULT_MODELS = {
    "openai":    "gpt-4o-mini",
    "anthropic": "claude-3-haiku-20240307",
    "gemini":    "gemini-1.5-flash",    # agregar
}
```

### Paso 4 — Configurar .env

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIza...
```

### Paso 5 — Instalar la dependencia

```bash
pip install google-generativeai
```

---

## 5. Schema de lead: agregar o quitar campos

El schema vive en `schemas/lead.py` y define los 36 campos estandar.

### Agregar un campo nuevo

Ejemplo: agregar `instagram_followers` (numero de seguidores).

**1. Agregar en `schemas/lead.py`:**

```python
# schemas/lead.py  (dentro de la clase LeadSchema)

# ── Presencia Social ──────────────────────────────────────────────────
facebook:            Optional[str] = None
instagram:           Optional[str] = None
instagram_followers: Optional[int] = None    # NUEVO
```

**2. Pedir el campo en el prompt de extraccion (`config/prompts.py`):**

```python
EXTRACTION_USER_TEMPLATE = """\
...
{
  ...
  "instagram": null,
  "instagram_followers": null,   // NUEVO
  ...
}
...
"""
```

**3. Agregar al scorer si aplica (`src/lead_scorer.py`):**

```python
_WEIGHTS: list[tuple[str, int]] = [
    ...
    ("instagram",           3),
    ("instagram_followers", 2),   # NUEVO — ajustar suma a 100
    ...
]
_MAX_SCORE = sum(w for _, w in _WEIGHTS)
```

**4. Verificar que `to_export_dict()` lo incluye**: el metodo ya itera sobre
`model_dump()`, por lo que cualquier campo nuevo se exporta automaticamente
al CSV y JSON sin cambios adicionales.

### Quitar un campo

1. Eliminar de `LeadSchema` en `schemas/lead.py`
2. Eliminar del JSON template en `EXTRACTION_USER_TEMPLATE`
3. Eliminar de `_WEIGHTS` en `lead_scorer.py` (y recalibrar suma a 100)

---

## 6. Ajustar pesos del scorer

La tabla completa esta en `src/lead_scorer.py`:

```python
_WEIGHTS: list[tuple[str, int]] = [
    # Contacto directo (35 pts)
    ("email_general",    15),
    ("email_personal",   12),
    ("telefono",          8),

    # Personas clave (22 pts)
    ("nombre_dueno",     10),
    ("cargo_dueno",       5),
    ("linkedin_dueno",    7),

    # Identidad (15 pts)
    ("nombre_comercial",  5),
    ("categoria",         5),
    ("servicios",         5),

    # Presencia web/social (15 pts)
    ("sitio_web",         5),
    ("facebook",          3),
    ("instagram",         3),
    ("linkedin_empresa",  4),

    # Operacion (10 pts)
    ("horarios",          4),
    ("calificacion",      3),
    ("num_resenas",       3),

    # Premium (3 pts)
    ("email_status",      3),   # solo si valor == "verified"
]

_MAX_SCORE = sum(w for _, w in _WEIGHTS)  # debe ser 100
```

### Regla de consistencia

`_MAX_SCORE` se calcula automaticamente como la suma de todos los pesos. Para
que la escala sea 1-100, la suma debe ser exactamente 100. Si cambias los pesos,
asegurate de que sumen 100.

### Ejemplo: campana orientada a email

Si tu campana prioriza tener email verificado sobre cualquier otra cosa:

```python
_WEIGHTS: list[tuple[str, int]] = [
    ("email_general",    25),   # era 15
    ("email_personal",   20),   # era 12
    ("email_status",     10),   # era 3
    ("telefono",          5),   # era 8
    ("nombre_dueno",      8),   # era 10
    ("cargo_dueno",       4),   # era 5
    ("linkedin_dueno",    5),   # era 7
    ("nombre_comercial",  3),
    ("categoria",         3),
    ("servicios",         3),
    ("sitio_web",         3),
    ("facebook",          2),
    ("instagram",         2),
    ("linkedin_empresa",  3),
    ("horarios",          2),
    ("calificacion",      1),
    ("num_resenas",       1),
]
# suma = 100
```

---

## 7. Variables de entorno

Archivo: `.env` en la raiz del proyecto.

| Variable                      | Tipo   | Default         | Requerida      | Descripcion                                   |
| ----------------------------- | ------ | --------------- | -------------- | --------------------------------------------- |
| `LLM_PROVIDER`                | string | `openai`        | No             | Proveedor de IA: `openai` o `anthropic`       |
| `LLM_MODEL`                   | string | (por proveedor) | No             | Modelo especifico; si se omite usa el default |
| `OPENAI_API_KEY`              | string | —               | Si (openai)    | Clave de API de OpenAI                        |
| `ANTHROPIC_API_KEY`           | string | —               | Si (anthropic) | Clave de API de Anthropic                     |
| `APIFY_API_TOKEN`             | string | —               | Si             | Token para el actor de Google Maps en Apify   |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | string | —               | No             | Path al JSON de Service Account de GCP        |
| `GOOGLE_SPREADSHEET_ID`       | string | —               | No             | ID de la hoja de calculo de Google Sheets     |
| `PROXY_URL`                   | string | `None`          | No             | Proxy HTTP/SOCKS para el web crawler          |
| `MAX_COST_PER_RUN_USD`        | float  | `5.00`          | No             | Limite de gasto por ejecucion en dolares      |
| `MAX_CONCURRENT_REQUESTS`     | int    | `10`            | No             | Peticiones HTTP en paralelo (Fase 2)          |
| `MAX_REQUESTS_PER_SECOND`     | int    | `3`             | No             | Rate limit adicional para el crawler          |

### Modelos por defecto por proveedor

| `LLM_PROVIDER` | Modelo automatico         |
| -------------- | ------------------------- |
| `openai`       | `gpt-4o-mini`             |
| `anthropic`    | `claude-3-haiku-20240307` |

Para usar un modelo diferente sin cambiar el proveedor:

```env
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o
```

---

## 8. Control de costos

### Como se acumula el costo

Cada llamada al LLM registra su costo en `_session_cost` (modulo
`src/ai_extractor.py`). Por cada lead se hacen hasta 3 llamadas:

| Llamada                 | Modulo            | Tokens aprox.               |
| ----------------------- | ----------------- | --------------------------- |
| Extraccion (Fase 3)     | `ai_extractor.py` | 800 - 2000 in + 300 out     |
| Enriquecimiento x campo | `enricher.py`     | 500 in + 50 out (x2 campos) |
| Icebreaker (Fase 5)     | `icebreaker.py`   | 300 in + 60 out             |

### Formula de estimacion

```
costo_por_lead = (tokens_entrada × precio_in) + (tokens_salida × precio_out)
```

Precios referencia GPT-4o-mini (febrero 2026):

```
$0.150 / 1M tokens entrada
$0.600 / 1M tokens salida

Extraccion: ~1500 in + 300 out = $0.000225 + $0.000180 = ~$0.0004
Enrich x2:  ~1000 in + 100 out = $0.000150 + $0.000060 = ~$0.0002
Icebreaker: ~300  in + 60  out = $0.000045 + $0.000036 = ~$0.0001

Total aprox por lead (todas las fases): ~$0.0007 USD
```

### Estimacion antes de un run

```
leads × $0.0007 = costo estimado

100 leads  → ~$0.07
500 leads  → ~$0.35
1000 leads → ~$0.70
```

Estos son estimados con crawl + enriquecimiento + icebreaker habilitados.
Con `--no-enrich --no-premium` el costo cae a ~$0.0004/lead.

### Parada automatica

```python
# src/pipeline.py (dentro del loop secuencial)
current_cost = get_session_cost()
if current_cost >= settings.MAX_COST_PER_RUN_USD:
    stats.stopped_early = True
    break
```

La verificacion ocurre despues de completar el procesamiento de cada lead.
El checkpoint se conserva en disco para poder reanudar.

### Ajustar el limite

```env
# .env
MAX_COST_PER_RUN_USD=2.00    # reducir para pruebas
MAX_COST_PER_RUN_USD=20.00   # ampliar para runs grandes
```

---

## 9. Extender el enricher

### Como funciona internamente

`src/enricher.py` itera sobre `_ENRICHABLE_FIELDS` en orden de prioridad:

```python
_ENRICHABLE_FIELDS: list[tuple[str, str]] = [
    ("email_general",  "email de contacto del negocio"),
    ("email_personal", "email personal del dueno o director"),
    ("nombre_dueno",   "nombre del dueno, fundador o director del negocio"),
    ("cargo_dueno",    "cargo del dueno o director del negocio"),
    ("linkedin_dueno", "perfil de LinkedIn del dueno"),
]
```

Para cada campo:

1. Si ya tiene valor en el schema, se salta (no gasta busquedas).
2. Construye una query en `build_search_query()`.
3. Llama a DuckDuckGo con `max_results=3`.
4. Concatena los snippets.
5. Llama a la IA para extraer ese campo especifico desde los snippets.
6. Si encuentra valor, actualiza `lead_dict[field]`.
7. Decrementa el contador `searches_done`; se detiene en `max_searches`.

### Cambiar el orden de prioridad

Si para tu nicho el nombre del dueno es mas valioso que el email general:

```python
_ENRICHABLE_FIELDS: list[tuple[str, str]] = [
    ("nombre_dueno",   "nombre del dueno, fundador o director del negocio"),
    ("linkedin_dueno", "perfil de LinkedIn del dueno"),
    ("email_personal", "email personal del dueno o director"),
    ("email_general",  "email de contacto del negocio"),
    ("cargo_dueno",    "cargo del dueno o director del negocio"),
]
```

### Agregar una nueva fuente: LinkedIn Search

```python
# src/enricher.py — ejemplo de fuente adicional

def search_linkedin(nombre: str, ciudad: str) -> list[dict]:
    """Busca perfil de LinkedIn con query targetizada."""
    query = f'site:linkedin.com/in "{nombre}" {ciudad}'
    return search_duckduckgo(query, max_results=3)
```

Luego en `enrich_lead()`, agregar un bloque especifico:

```python
# Enriquecimiento especifico de LinkedIn (si linkedin_dueno sigue null)
if searches_done < max_searches and not lead_dict.get("linkedin_dueno"):
    results = search_linkedin(nombre, ciudad)
    searches_done += 1
    if results:
        snippets = snippets_to_text(results)
        valor = _extract_single_field(snippets, "perfil de LinkedIn del dueno")
        if valor:
            lead_dict["linkedin_dueno"] = valor
```

### Agregar un campo nuevo al enriquecimiento

Para enriquecer un campo que agregaste al schema (por ejemplo `twitter`):

```python
# 1. Agregar en _ENRICHABLE_FIELDS
_ENRICHABLE_FIELDS.append(
    ("twitter", "perfil de Twitter/X del negocio o su dueno")
)

# 2. Agregar la query en build_search_query()
queries = {
    ...
    "twitter": f"{base} Twitter X perfil",
}
```

---

_Documento generado para LocalNexus Intelligence Pipeline — Fase 7_
