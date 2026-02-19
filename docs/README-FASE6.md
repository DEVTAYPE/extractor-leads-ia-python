# Fase 6 — Pipeline Completo y Exportacion

> Orquestador end-to-end · CSV/JSON local · Google Sheets en tiempo real · CLI Typer

---

## Resumen

La Fase 6 conecta todos los modulos anteriores en un flujo unico ejecutable
desde la linea de comandos. Un solo comando extrae, procesa y exporta un
batch completo de leads.

| Archivo                  | Rol                                            |
| ------------------------ | ---------------------------------------------- |
| `src/pipeline.py`        | Orquesta Fases 2-5 para un batch de leads      |
| `src/exporter.py`        | Guarda resultados en CSV, JSON y Google Sheets |
| `main.py`                | CLI Typer: punto de entrada del sistema        |
| `tests/test_pipeline.py` | 19 tests con mocks                             |

Tests: `tests/test_pipeline.py` — **19/19 OK** (mocks, sin red ni IA real)

---

## Flujo completo

```
python main.py -k "Dentistas" -l "Madrid" -m 50
       |
       v
[Fase 1]  extract_maps_leads()       <- Apify Google Maps
       |
       v  (lista de dicts raw)
[Fase 2]  crawl_business_site()      <- parallel asyncio.Semaphore
       |
       v  (textos por lead)
[Fase 3]  extract_lead_data()        <- AI (OpenAI / Anthropic)
       |
       v
[Fase 4]  enrich_lead()              <- DuckDuckGo + AI
       |
       v
[Fase 5]  verify_email()             <- MX + SMTP
          score_lead()               <- reglas locales
          generate_icebreaker()      <- AI (si score >= 20)
       |
       v
[Fase 6]  save_csv() + save_json()   <- output/results/
          sync_lead_to_sheets()      <- Google Sheets (tiempo real)
       |
       v
       Resumen en consola
```

---

## CLI (`main.py`)

### Uso

```bash
python main.py --keyword "Dentistas" --location "Madrid" --max 50
```

### Opciones

| Flag              | Defecto        | Descripcion                                     |
| ----------------- | -------------- | ----------------------------------------------- |
| `-k / --keyword`  | requerido      | Termino de busqueda (ej: "Dentistas")           |
| `-l / --location` | requerido      | Ciudad o zona geografica (ej: "Madrid")         |
| `-m / --max`      | 10             | Maximo de leads a extraer de Google Maps        |
| `--no-crawl`      | False          | Saltar Fase 2 (solo datos de Maps)              |
| `--no-enrich`     | False          | Saltar Fase 4 (DuckDuckGo)                      |
| `--no-premium`    | False          | Saltar Fase 5 (email verify, score, icebreaker) |
| `--no-sheets`     | False          | No exportar a Google Sheets                     |
| `-o / --output`   | output/results | Carpeta para CSV y JSON                         |
| `-v / --verbose`  | False          | Logs DEBUG detallados                           |

### Ejemplos

```bash
# Run completo: 50 dentistas en Madrid
python main.py -k "Dentistas" -l "Madrid" -m 50

# Solo extraccion + IA, sin DuckDuckGo ni premium
python main.py -k "Fontaneros" -l "Barcelona" -m 20 --no-enrich --no-premium

# Run rapido sin Sheets ni premium (desarrollo/testing)
python main.py -k "Clinicas" -l "Valencia" -m 10 --no-premium --no-sheets

# Con logs detallados para debug
python main.py -k "Abogados" -l "Sevilla" -m 5 -v
```

---

## Pipeline (`src/pipeline.py`)

### Funcion principal

```python
leads, stats = asyncio.run(run_pipeline(raw_leads, opts=opts, on_lead_done=cb))
```

### PipelineOptions

```python
from src.pipeline import PipelineOptions

opts = PipelineOptions(
    crawl   = True,   # Fase 2: web crawl
    enrich  = True,   # Fase 4: DuckDuckGo
    premium = True,   # Fase 5: email_validator + scorer + icebreaker
    max_enrich_searches  = 2,   # Limite searches por lead en Fase 4
    icebreaker_min_score = 20,  # Score minimo para generar icebreaker
)
```

### RunStats

El objeto `RunStats` devuelto contiene:

| Campo             | Descripcion                            |
| ----------------- | -------------------------------------- |
| `total`           | Total de leads recibidos               |
| `procesados`      | Leads completados sin error            |
| `con_email`       | Leads con al menos un email encontrado |
| `con_dueno`       | Leads con nombre del dueno/director    |
| `emails_verified` | Leads con `email_status = "verified"`  |
| `errores`         | Leads que fallaron                     |
| `costo_usd`       | Costo total de la sesion IA            |
| `tiempo_seg`      | Tiempo total de ejecucion en segundos  |

```python
stats.print_summary()
# ========================================
#   LocalNexus -- Resumen del run
# ========================================
#   Total leads:      50
#   Procesados OK:    48
#   Con email:        36
#   Con nombre dueno: 24
#   Emails verified:  29
#   Errores:          2
#   Costo total:      $0.0384 USD
#   Tiempo total:     142.3s
#   Costo por lead:   $0.0008 USD
# ========================================
```

### Arquitectura de concurrencia

```
Fase 2 (crawl)        → asyncio.gather() + Semaphore(MAX_CONCURRENT_REQUESTS)
Fases 3-5 (AI/enrich) → secuencial (controlar costos, evitar rate limits)
```

El `MAX_CONCURRENT_REQUESTS` se configura en `.env` (default: 10).

### Callback `on_lead_done`

El pipeline acepta un callback opcional que se llama tras procesar cada lead.
Util para exportar a Google Sheets en tiempo real sin esperar al batch completo:

```python
def on_lead_done(lead: LeadSchema, index: int):
    sync_lead_to_sheets(lead, spreadsheet_id)

leads, stats = asyncio.run(run_pipeline(raw_leads, on_lead_done=on_lead_done))
```

---

## Exportador (`src/exporter.py`)

### CSV

```python
from src.exporter import save_csv

filepath = save_csv(leads)
# -> "output/results/20260219_143022_leads.csv"
```

- Las listas (`servicios`, `tecnologias`) se aplanan con `" | "`.
- Encoding UTF-8, compatible con Excel y Google Sheets.
- Si `filepath=None`, genera nombre automatico con timestamp.

### JSON

```python
from src.exporter import save_json

filepath = save_json(leads)
# -> "output/results/20260219_143022_leads.json"
```

- Las listas se mantienen como arrays (estructura completa de `LeadSchema`).
- Formato indentado con 2 espacios.
- `ensure_ascii=False` para caracteres acentuados.

### Google Sheets

La integracion requiere tres pasos de configuracion en `.env`:

```env
GOOGLE_SERVICE_ACCOUNT_JSON=credentials/service-account.json
GOOGLE_SPREADSHEET_ID=1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms
```

**Inicializar hoja (una vez por run):**

```python
from src.exporter import setup_sheets_header
setup_sheets_header(spreadsheet_id, worksheet_name="Leads")
```

**Exportar fila en tiempo real:**

```python
from src.exporter import sync_lead_to_sheets
success = sync_lead_to_sheets(lead, spreadsheet_id)
# True  -> fila escrita
# False -> fallo (no interrumpe el pipeline)
```

---

## Archivos de salida

```
output/
└── results/
    ├── 20260219_1430_dentistas.csv
    ├── 20260219_1430_dentistas.json
    └── ...
```

El nombre del archivo incluye timestamp + slug del keyword para facilitar
el rastreo de multiples runs.

---

## Tests

Archivo: `tests/test_pipeline.py`

```
19 tests  /  2 modulos  /  0 llamadas reales (mocks + archivos temporales)
```

| Modulo      | Tests | Cubre                                                     |
| ----------- | ----- | --------------------------------------------------------- |
| pipeline.py | 13    | RunStats, PipelineOptions, \_process_single, run_pipeline |
| exporter.py | 6     | CSV/JSON crear/leer/verificar, Sheets fallo gracioso      |

Ejecutar:

```bash
python tests/test_pipeline.py
```

---

## Estructura de archivos (Fase 6)

```
src/
    pipeline.py        # Orquestador Fases 2-5
    exporter.py        # CSV, JSON, Google Sheets

main.py                # CLI entry point (Typer)

tests/
    test_pipeline.py   # 19 tests con mocks

output/
    results/           # CSV y JSON generados por el pipeline
```
