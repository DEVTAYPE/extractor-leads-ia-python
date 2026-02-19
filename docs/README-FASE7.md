# Fase 7 — Hardening y Produccion

> Logging estructurado · Checkpoints · Alerta de costo · CLI completo

---

## Resumen

La Fase 7 hace el sistema robusto para correr en produccion sin supervision:
si falla a mitad, se puede reanudar; si el costo sube demasiado, para solo;
cada run deja un archivo de log para diagnostico.

| Archivo                   | Rol                                             |
| ------------------------- | ----------------------------------------------- |
| `src/logger_setup.py`     | Logging a consola + archivo por run             |
| `src/checkpoint.py`       | Guarda progreso, permite reanudar run cortado   |
| `src/pipeline.py`         | Integra checkpoint + parada por limite de costo |
| `main.py`                 | `--resume` flag, genera run_id, usa logger      |
| `tests/test_hardening.py` | 21 tests con mocks y archivos temporales        |

Tests: `tests/test_hardening.py` — **21/21 OK**

---

## Logger estructurado (`src/logger_setup.py`)

### Que hace

Configura dos destinos de log simultaneamente por cada run:

| Destino | Nivel          | Formato                                   |
| ------- | -------------- | ----------------------------------------- |
| Consola | INFO (default) | `HH:MM:SS [LEVEL] mensaje`                |
| Archivo | DEBUG siempre  | `YYYY-MM-DD HH:MM:SS [LEVEL] modulo: msg` |

El archivo se guarda en `logs/<run_id>.log` con rotacion automatica (5 MB, 3 backups).

### API publica

```python
from src.logger_setup import setup_logging

log_path = setup_logging(
    run_id  = "20260219_1430_dentistas",
    verbose = False,    # True para ver DEBUG en consola
    log_dir = "logs/",  # opcional, default: logs/ en la raiz
)
# -> "logs/20260219_1430_dentistas.log"
```

### Archivo de log

```
2026-02-19 14:30:01 [INFO    ] src.pipeline: Pipeline iniciado: 50 leads
2026-02-19 14:30:02 [INFO    ] src.web_crawler: Crawl OK: clinicalopez.es (3412 chars)
2026-02-19 14:30:03 [DEBUG   ] src.ai_extractor: Costo acumulado sesion: $0.0004
2026-02-19 14:30:04 [INFO    ] src.ai_extractor: Extraccion OK | email=info@cl.es | dueno=Dr. Lopez
2026-02-19 14:31:10 [WARNING ] src.pipeline: LIMITE DE COSTO alcanzado: $5.0001 >= $5.00
```

---

## Sistema de Checkpoints (`src/checkpoint.py`)

### Que hace

Guarda el progreso del pipeline en `output/checkpoints/<run_id>.json`.
Si el proceso se interrumpe (error, Ctrl+C, limite de costo), el siguiente
run puede saltar los leads ya procesados.

### Estructura del checkpoint

```json
{
  "run_id": "20260219_1430_dentistas",
  "keyword": "Dentistas",
  "location": "Madrid",
  "started_at": "2026-02-19T14:30:00",
  "updated_at": "2026-02-19T14:31:22",
  "total_raw": 50,
  "processed_count": 23,
  "processed_hashes": ["abc123", "def456", "..."],
  "results_filepath": "output/results/20260219_1430_dentistas.json"
}
```

### Identificacion de leads

Cada lead se identifica por un hash MD5 de `nombre_comercial + direccion`,
el mismo mecanismo que usa `maps_extractor` para la deduplicacion.

### Ciclo de vida

```
run nuevo                    run que falla                run reanudado
---------                    -------------                -------------
cp.start(total_raw=50)       cp.start(...)                cp = CheckpointManager.load(run_id)
  |                            |                            |
  | (por cada lead)            | (por cada lead)            cp.filter_pending(raw_leads)
  v                            v                              -> saltar 23, procesar 27
cp.record(raw_lead, count)   cp.record(raw_lead, count)
  |                            |
  v                            v-- [ FALLO / Ctrl+C ]      ... procesar pendientes ...
cp.complete()                checkpoint conservado           |
-> borra el .json            en disco                       cp.complete()
                                                            -> borra el .json
```

### API publica

```python
from src.checkpoint import CheckpointManager

# Nuevo run
cp = CheckpointManager(run_id, keyword="Dentistas", location="Madrid")
cp.start(total_raw=50)

# Registrar progreso (dentro del pipeline)
cp.record(raw_lead, results_count=len(results))

# Reanudar
cp = CheckpointManager.load("20260219_1430_dentistas")
pending = cp.filter_pending(raw_leads)   # filtra los ya procesados

# Completar
cp.complete()   # borra el archivo .json

# Ver runs pendientes
CheckpointManager.list_available()
# -> ["20260219_1430_dentistas", "20260218_0900_fontaneros"]
```

---

## Alerta y parada por costo (`src/pipeline.py`)

### Comportamiento

Despues de procesar cada lead, `run_pipeline` compara el costo acumulado
contra `MAX_COST_PER_RUN_USD` del `.env`.

| Condicion                          | Accion                                   |
| ---------------------------------- | ---------------------------------------- |
| `costo_actual < MAX_COST_PER_RUN`  | Continuar normalmente                    |
| `costo_actual >= MAX_COST_PER_RUN` | Log WARNING + print en consola + `break` |

Cuando el pipeline se detiene por costo:

- `stats.stopped_early = True`
- El checkpoint se **conserva** en disco
- Se exportan los leads ya procesados a CSV/JSON
- Se imprime el comando para reanudar

### Configuracion

```env
# .env
MAX_COST_PER_RUN_USD=5.00   # default: $5.00 por run
```

---

## CLI con `--resume` (`main.py`)

### run_id

Cada ejecucion genera un `run_id` unico basado en timestamp + keyword:

```
20260219_1430_dentistas
20260219_1430_fontaneros_madr
```

El `run_id` identifica el log file y el checkpoint del run.

### Reanudar un run interrumpido

```bash
# Ver qué checkpoints existen
ls output/checkpoints/

# Reanudar el run con el mismo keyword y location
python main.py --resume 20260219_1430_dentistas -k "Dentistas" -l "Madrid" --max 50
```

El flag `--resume` hace que el pipeline:

1. Cargue el checkpoint del `run_id` indicado
2. Cargue los resultados JSON previos (si existen)
3. Filtre los leads ya procesados con `filter_pending()`
4. Procese solo los pendientes
5. Combine resultados previos + nuevos en el CSV/JSON final

### Flujo con logging

```
python main.py -k "Dentistas" -l "Madrid" -m 50
[Log] logs/20260219_1430_dentistas.log    <- ruta impresa al inicio

========================================
  LocalNexus Intelligence Pipeline
========================================
  run_id:   20260219_1430_dentistas
  ...
```

---

## Tests

Archivo: `tests/test_hardening.py`

```
21 tests  /  3 modulos  /  archivos temporales (sin red, sin IA)
```

| Modulo               | Tests | Cubre                                                   |
| -------------------- | ----- | ------------------------------------------------------- |
| logger_setup.py      | 6     | crea archivo, escribe, INFO/DEBUG, no duplicados        |
| checkpoint.py        | 8     | start, record, filter_pending, load, complete, errors   |
| pipeline integracion | 3     | checkpoint en pipeline, parada por costo, stopped_early |

Ejecutar:

```bash
python tests/test_hardening.py
```

---

## Estructura de archivos (Fase 7)

```
src/
    logger_setup.py    # Logging estructurado + archivo por run
    checkpoint.py      # Persistencia de progreso del run

main.py                # + --resume flag, run_id, usa setup_logging()
src/pipeline.py        # + checkpoint.record() + parada por costo

logs/
    20260219_1430_dentistas.log   # Un archivo por run

output/
    checkpoints/
        20260219_1430_dentistas.json   # Progreso del run si no termino

tests/
    test_hardening.py  # 21 tests con mocks y archivos temporales
```

---

## Variables de entorno relevantes

```env
MAX_COST_PER_RUN_USD=5.00        # Limite de costo por run (default: $5)
MAX_CONCURRENT_REQUESTS=10       # Semaforo para crawl paralelo
```

---

## Escenario completo de uso en produccion

```bash
# 1. Run normal - 500 leads
python main.py -k "Dentistas" -l "Madrid" -m 500

# 2. El pipeline procesa 312 leads y se detiene por limite de costo
#    -> Checkpoint guardado: output/checkpoints/20260219_1430_dentistas.json
#    -> Resultados parciales: output/results/20260219_1430_dentistas.json
#    -> Log completo: logs/20260219_1430_dentistas.log

# 3. Subir el limite y reanudar
#    (editar .env: MAX_COST_PER_RUN_USD=10.00)
python main.py --resume 20260219_1430_dentistas -k "Dentistas" -l "Madrid" -m 500

# 4. El pipeline salta los 312 ya procesados y procesa los 188 restantes
#    -> Checkpoint eliminado al completar
#    -> CSV/JSON final con los 500 leads combinados
```
