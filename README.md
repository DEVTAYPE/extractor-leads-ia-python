# LocalNexus Intelligence Pipeline

> Motor de Prospección Local Impulsado por IA de Bajo Costo

---

## Descripcion del Proyecto

LocalNexus es un pipeline de datos automatizado que transforma listados geograficos de Google Maps en bases de datos de ventas enriquecidas. El sistema no "copia" lo que ve en el mapa, sino que ejecuta una auditoria digital profunda de cada negocio detectado.

A traves de un proceso de 5 etapas, el software visita el sitio web del negocio, identifica quienes son las personas clave y utiliza Inteligencia Artificial (Claude 3 Haiku) para extraer datos estructurados, perfiles sociales y correos electronicos verificados — todo por un costo operativo de aproximadamente **$0.008 USD por contacto**.

---

## Por que existe

En el mercado B2B existen gigantes como LinkedIn Sales Navigator o Apollo, pero tienen un punto ciego: el negocio local (plomeros, techadores, clinicas dentales, talleres mecanicos). Estos negocios rara vez tienen perfiles actualizados en plataformas corporativas, pero son extremadamente activos en Google Maps.

El problema tradicional: extraer datos de Google Maps solo da el telefono general y el nombre del negocio. Conseguir el nombre del dueno y su correo personal requeria investigacion manual costosa o herramientas de scraping caras ($0.20 - $0.50 por lead) que suelen entregar datos obsoletos.

**LocalNexus rompe esa barrera**, usando LLMs como "investigador virtual" que navega, lee y extrae informacion critica a una fraccion del costo actual.

---

## Metricas de Rendimiento Objetivo

| Metrica                           | Valor                              |
| --------------------------------- | ---------------------------------- |
| Velocidad                         | ~50 leads completos cada 4 minutos |
| Costo por lead                    | ~$0.008 USD                        |
| Costo por 1,000 contactos         | ~$8 USD                            |
| Tasa de hallazgo de emails        | ~75% validos                       |
| Tasa de identificacion de dueno   | ~50% en nichos de servicios        |
| Reduccion de costo vs competencia | hasta 95%                          |

---

## Casos de Uso

- **Agencias de Marketing Digital** — Auditorias web a negocios con presencia pobre en redes sociales.
- **Empresas SaaS** — Vender herramientas de gestion a duenos de negocios locales.
- **Equipos de Ventas Salientes** — Alimentar CRMs con datos frescos y altamente segmentados por ubicacion.

> Nota estrategica: Este proyecto no vende "datos", vende "puntos de entrada". El valor no esta en la lista de correos, sino en la precision de saber exactamente quien es el dueno y que le falta a su negocio antes de hacer la primera llamada.

---

## Arquitectura General (3 Capas)

```
┌─────────────────────────────────────────────────────────┐
│  CAPA 1 — Extraccion Geografica                         │
│  Apify → Google Maps → Listados crudos                  │
└───────────────────────┬─────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────┐
│  CAPA 2 — Crawling Selectivo                            │
│  Algoritmo de navegacion → /about /team /contact        │
│  (Solo texto relevante, sin descargar el sitio entero)  │
└───────────────────────┬─────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────┐
│  CAPA 3 — Inteligencia de Datos                         │
│  Claude 3 Haiku → JSON estructurado (36 campos)         │
└─────────────────────────────────────────────────────────┘
```

---

## Stack Tecnologico

| Componente          | Tecnologia                     |
| ------------------- | ------------------------------ |
| Lenguaje            | Python 3.10+                   |
| HTTP Client         | httpx (asincrono)              |
| IA / LLM            | Anthropic API — Claude 3 Haiku _(configurable, ver seccion LLM Provider)_ |
| Google Sheets       | gspread                        |
| Parsing HTML        | BeautifulSoup4                 |
| Validacion de datos | pydantic                       |
| Scraping Maps       | Apify                          |
| Busqueda externa    | DuckDuckGo Search API          |
| Secretos            | python-dotenv (.env)           |

---

## Los 36 Campos de Datos

| Categoria        | Campos                                                                |
| ---------------- | --------------------------------------------------------------------- |
| Identidad        | Nombre legal, Nombre comercial, Categoria Maps, Reseñas, Calificacion |
| Ubicacion        | Direccion, Ciudad, Codigo Postal, Coordenadas GPS                     |
| Contacto Directo | Emails (general y personal), Telefonos, URL formulario de contacto    |
| Personas Clave   | Nombre del Dueno, Cargo, LinkedIn del Dueno, Perfiles del equipo      |
| Presencia Social | Facebook, Instagram, LinkedIn, TikTok, YouTube                        |
| Operacion        | Horarios de atencion, Servicios ofrecidos, Tecnologias detectadas     |

---

## Diferenciadores

- **Extraccion "Dueno a Dueno"** — Identifica nombres y cargos que no estan en bases de datos publicas, extrayendolos de la seccion "Nuestro Equipo" de la web.
- **Enriquecimiento en Cascada** — Si la web no tiene el dato, el sistema realiza busqueda secundaria en DuckDuckGo para encontrar menciones del dueno en directorios locales.
- **Costo Disruptivo** — Hasta 95% mas barato que proveedores tradicionales de leads.
- **Validacion Integrada** — Modulo de verificacion SMTP que asegura que los correos sean entregables.
- **Generador de Icebreakers** — La IA redacta la primera linea del correo de ventas basandose en lo que leyo en la web del negocio.
- **Lead Scoring** — Algoritmo que califica al lead de 1 a 100 segun su potencial (ej: muchas resenas + web vieja = lead "caliente" para agencia de diseño).
- **Deduplicacion Inteligente** — Hash por Nombre + Direccion para evitar procesar dos veces el mismo negocio.

---

## LLM Provider — Cambio de Modelo

El motor de IA esta disenado con una **interfaz unica intercambiable**. Cambiar de proveedor no requiere tocar la logica del pipeline, solo ajustar la variable de entorno o comentar/descomentar una linea en `config/settings.py`.

### Proveedores soportados

| Proveedor | Modelo por defecto | Variable |
|---|---|---|
| **Anthropic** _(por defecto)_ | `claude-3-haiku-20240307` | `LLM_PROVIDER=anthropic` |
| OpenAI | `gpt-4o-mini` | `LLM_PROVIDER=openai` |

> Agregar un nuevo proveedor (Gemini, Mistral, etc.) solo requiere implementar la clase base `LLMProvider` en un archivo nuevo dentro de `/src/providers/`.

### Como cambiar de proveedor

**Opcion A — via `.env` (recomendada):**
```env
LLM_PROVIDER=openai        # cambiar a OpenAI
LLM_MODEL=gpt-4o-mini      # modelo especifico opcional
```

**Opcion B — comentar/descomentar en `config/settings.py`:**
```python
# --- Seleccion de proveedor LLM ---
# Descomenta el que quieras usar y comenta el otro

from src.providers.anthropic_provider import AnthropicProvider as LLMProvider  # DEFAULT
# from src.providers.openai_provider import OpenAIProvider as LLMProvider
```

### Comparativa de costo estimado por 1,000 leads

| Modelo | Costo estimado / 1k leads | Notas |
|---|---|---|
| Claude 3 Haiku | ~$0.008 USD | Recomendado para produccion |
| GPT-4o-mini | ~$0.012 USD | Alternativa si Anthropic no esta disponible |

---

## Fases de Desarrollo

### Fase 0 — Fundamentos y Setup del Proyecto

**Objetivo:** Tener el proyecto configurado, con estructura base y las conexiones a APIs funcionando.

**Entregables:**

- Estructura de directorios del proyecto
- Configuracion de entorno virtual y dependencias (`requirements.txt`)
- Archivo `.env` con todas las variables necesarias (Anthropic, Apify, Google Sheets)
- Script de prueba que valide conexion a cada API por separado
- `.gitignore` configurado para no exponer secretos

**Checklist:**

- [ ] Repositorio inicializado
- [ ] `requirements.txt` con todas las librerias del stack
- [ ] Prueba de conexion a Anthropic API (ping con Haiku)
- [ ] Prueba de conexion a Apify
- [ ] Prueba de conexion a Google Sheets via gspread
- [ ] Estructura de carpetas definida (`/src`, `/config`, `/output`, `/tests`)

---

### Fase 1 — Extractor de Google Maps (Capa 1)

**Objetivo:** Extraer listados crudos de Google Maps usando Apify, dada una palabra clave y ubicacion.

**Entregables:**

- Modulo `maps_extractor.py` que reciba `(keyword, location, max_results)` y devuelva una lista de diccionarios con datos crudos
- Guardado temporal en JSON local para no re-extraer en iteraciones de desarrollo
- Deduplicacion basica por nombre + direccion (hash)
- Logging de cuantos registros se extrajeron y cuantos se filtraron por duplicado

**Checklist:**

- [ ] Llamada a Apify Google Maps Scraper configurada
- [ ] Parseo del resultado crudo a estructura interna estandar
- [ ] Funcion de deduplicacion por hash (nombre + direccion)
- [ ] Persistencia local del resultado crudo en `/output/raw/`
- [ ] Tests unitarios del modulo

**Resultado esperado:** Lista de N negocios con: nombre, direccion, telefono, URL del sitio web, calificacion, numero de resenas.

---

### Fase 2 — Deep Crawler de Sitios Web (Capa 2)

**Objetivo:** Dado el sitio web de un negocio, navegar automaticamente a las paginas con mayor probabilidad de tener datos de contacto y personas clave.

**Entregables:**

- Modulo `web_crawler.py` asincrono (httpx + asyncio)
- Algoritmo de prioridad de URLs: detectar `/about`, `/team`, `/contact`, `/nosotros`, `/equipo`, `/contacto` y variantes
- Limpieza del HTML con BeautifulSoup4 para extraer solo texto plano (reducir tokens para la IA)
- Manejo de errores: 404, timeout, redirect, sitios sin SSL
- Rate limiting configurable (max requests por segundo)

**Checklist:**

- [ ] Funcion `fetch_page(url)` asincrona con manejo de reintentos (retry logic)
- [ ] Funcion `discover_priority_urls(base_url)` que detecte sub-paginas relevantes
- [ ] Limpiador HTML → texto plano (remover scripts, estilos, nav, footer)
- [ ] Soporte de proxies residenciales (configurable desde `.env`)
- [ ] Rate limiter implementado (ej: max 3 req/seg por dominio)
- [ ] Tests con sitios de ejemplo

**Resultado esperado:** Texto limpio de las paginas mas relevantes del sitio web, listo para enviar a la IA.

---

### Fase 3 — Motor de Extraccion con IA (Capa 3)

**Objetivo:** Transformar texto crudo en un objeto JSON estructurado con los 36 campos definidos, a traves de un motor de IA intercambiable por proveedor.

**Modelo por defecto:** Claude 3 Haiku (Anthropic) — razon: menor costo por token, suficientemente capaz para extraccion estructurada. Ver seccion [LLM Provider — Cambio de Modelo](#llm-provider--cambio-de-modelo) para cambiar de proveedor.

**Entregables:**

- Modulo `ai_extractor.py` con interfaz unica `extract(text: str) -> LeadSchema`
- Implementaciones intercambiables por proveedor en `/src/providers/`
- Prompt de extraccion estructurada (system + user prompt) versionado en `config/prompts.py`
- Schema pydantic que valide el JSON resultante campo por campo
- Manejo de alucinaciones: si la IA inventa un dato, el schema lo rechaza y lo marca como `null`
- Calculo de costo por llamada (tokens input + output × precio del modelo activo)

**Checklist:**

- [ ] Interfaz base `LLMProvider` (clase abstracta o protocolo) en `/src/providers/base.py`
- [ ] Implementacion `AnthropicProvider` (Claude 3 Haiku) — activada por defecto
- [ ] Implementacion `OpenAIProvider` (GPT-4o-mini) — disponible para comentar/descomentar
- [ ] Selector de proveedor via variable de entorno `LLM_PROVIDER=anthropic` o `LLM_PROVIDER=openai`
- [ ] Prompt de sistema con instrucciones de extraccion para los 36 campos
- [ ] Parseo de respuesta a objeto pydantic
- [ ] Campos opcionales marcados como `Optional[str] = None` (no forzar datos que no existen)
- [ ] Logger de costo acumulado por sesion (adaptado al pricing de cada proveedor)
- [ ] Tests con textos de ejemplo (mock, sin gastar tokens reales)

**Resultado esperado:** Por cada negocio, un objeto JSON validado con los 36 campos, con `null` en los que no se encontraron.

---

### Fase 4 — Enriquecimiento Externo (Cascada)

**Objetivo:** Para los campos criticos que quedaron en `null` (email, nombre del dueno), hacer una busqueda secundaria automatica en DuckDuckGo.

**Entregables:**

- Modulo `enricher.py`
- Logica de query construction: ej. `"Fontaneria Lopez Madrid" + "dueno" OR "propietario" OR "fundador"`
- Extraccion del primer resultado relevante y re-envio a la IA para re-extraer el dato puntual
- Limite de 2 intentos de enriquecimiento por campo para controlar costos

**Checklist:**

- [ ] Funcion `search_duckduckgo(query)` que devuelva los primeros N resultados
- [ ] Logica de decision: "si email == null, construir query y buscar"
- [ ] Re-llamada a la IA con texto acotado del resultado de busqueda
- [ ] Control de costos: max 2 busquedas externas por negocio
- [ ] Tests con casos donde la web original no tiene email

**Resultado esperado:** Tasa de hallazgo de emails mejorada despues del enriquecimiento.

---

### Fase 5 — Modulos Premium (Validacion + Scoring + Icebreakers)

**Objetivo:** Agregar los diferenciadores de valor que hacen al sistema vendible como servicio.

**Entregables:**

**5a — Validador SMTP:**

- Modulo `email_validator.py`
- Verificacion de MX records + conexion SMTP sin enviar email
- Campo `email_status`: `"verified"` / `"risky"` / `"invalid"`

**5b — Lead Scoring:**

- Modulo `lead_scorer.py`
- Algoritmo de puntuacion 1-100 basado en reglas configurables
- Ejemplos de reglas: muchas resenas (+20 pts), web con tecnologia vieja (+15 pts para agencia), sin presencia social (+10 pts para SMM agency, etc.)
- Score guardado como campo adicional en el JSON

**5c — Generador de Icebreakers:**

- Llamada adicional a Claude Haiku con el perfil completo del negocio
- Output: primera linea personalizada para el correo de ventas
- Ej: _"Vi que Fontaneria Lopez lleva 15 anos en Madrid y aun no tiene perfil de Instagram — eso es exactamente lo que nosotros resolvemos en 30 dias."_

**Checklist:**

- [x] Validador SMTP implementado y testeado (`src/email_validator.py`, 9 tests)
- [x] Sistema de reglas del lead scorer documentado y configurable (`src/lead_scorer.py`, pesos en `_WEIGHTS`)
- [x] Prompt de icebreaker optimizado (< 200 tokens entrada, `config/prompts.py`)
- [x] Todos los campos nuevos agregados al schema pydantic (`email_status`, `lead_score`, `icebreaker`)

**Documentacion detallada:** `docs/README-FASE5.md`

---

### Fase 6 — Pipeline Completo y Exportacion

**Objetivo:** Conectar todas las fases en un pipeline orquestado, con exportacion a Google Sheets y CSV/JSON.

**Entregables:**

- `main.py` / `pipeline.py` que orqueste todas las fases en orden
- Ejecucion asincrona con control de concurrencia (procesar N negocios en paralelo sin saturar APIs)
- Modulo `exporter.py`:
  - Sincronizacion en tiempo real con Google Sheets (fila por fila a medida que se procesan)
  - Exportacion a CSV y JSON al final del run
- Dashboard de resumen post-run: cuantos procesados, cuantos con email, costo total, tiempo total

**Checklist:**

- [x] Pipeline end-to-end en `src/pipeline.py` con `run_pipeline()` + `PipelineOptions`
- [x] Ejecucion asincrona con `asyncio.gather()` y `Semaphore(MAX_CONCURRENT_REQUESTS)`
- [x] Google Sheets: `setup_sheets_header()` + `sync_lead_to_sheets()` fila a fila
- [x] Exportacion a `output/results/YYYYMMDD_HHMM_keyword.csv` y `.json`
- [x] Resumen `RunStats.print_summary()` en consola al finalizar
- [x] CLI Typer completo en `main.py` con flags `--no-crawl/enrich/premium/sheets`

**Documentacion detallada:** `docs/README-FASE6.md`

---

### Fase 7 — Hardening y Produccion

**Objetivo:** Hacer el sistema robusto, observable y listo para correr en produccion sin supervision constante.

**Entregables:**

- Sistema de logging estructurado (niveles: DEBUG, INFO, WARNING, ERROR) con archivos de log por run
- Checkpoint system: si el pipeline se interrumpe a mitad, puede reanudarlo desde donde quedo (basado en estado guardado en JSON)
- Documentacion de configuracion completa
- CLI basico: `python main.py --keyword "Dentistas" --location "Madrid" --max 500`
- Monitoreo de costos con alertas si se supera un umbral configurable

**Checklist:**

- [x] Logger con `RotatingFileHandler` a `logs/<run_id>.log` (5 MB, 3 backups)
- [x] Checkpoint en `output/checkpoints/<run_id>.json` con `CheckpointManager`
- [x] CLI Typer completo con `--resume <run_id>` para reanudar runs interrumpidos
- [x] Alerta de costo: `run_pipeline` para al superar `MAX_COST_PER_RUN_USD` y conserva checkpoint
- [x] `run_id` unico por run (`YYYYMMDD_HHMM_keyword`) identifica log + checkpoint

**Documentacion detallada:** `docs/README-FASE7.md`

---

## Mapa de Dependencias entre Fases

```
Fase 0 (Setup)
    │
    ▼
Fase 1 (Maps Extractor) ──────────────────────────┐
    │                                              │
    ▼                                              │
Fase 2 (Web Crawler)                     Opcional: correr
    │                                    Fase 1 por separado
    ▼                                    para batch de URLs
Fase 3 (AI Extractor)
    │
    ▼
Fase 4 (Enricher) ← depende de resultados de Fase 3
    │
    ▼
Fase 5 (Premium Modules) ← depende de datos completos
    │
    ▼
Fase 6 (Pipeline + Export)
    │
    ▼
Fase 7 (Produccion)
```

---

## Estructura de Directorios (Target)

```
localnexus/
├── .env                        # Variables de entorno (no commitear)
├── .gitignore
├── requirements.txt
├── main.py                     # Entry point del pipeline
│
├── src/
│   ├── maps_extractor.py       # Fase 1
│   ├── web_crawler.py          # Fase 2
│   ├── ai_extractor.py         # Fase 3 — interfaz unica del motor IA
│   ├── providers/
│   │   ├── base.py             # Clase abstracta LLMProvider
│   │   ├── anthropic_provider.py  # Claude 3 Haiku (DEFAULT — descomentar en settings.py)
│   │   └── openai_provider.py     # GPT-4o-mini (comentado por defecto)
│   ├── enricher.py             # Fase 4
│   ├── email_validator.py      # Fase 5a
│   ├── lead_scorer.py          # Fase 5b
│   ├── icebreaker.py           # Fase 5c
│   ├── pipeline.py             # Fase 6 — orquestador
│   └── exporter.py             # Fase 6 — exportacion
│
├── config/
│   ├── settings.py             # Configuracion centralizada
│   ├── prompts.py              # Prompts de la IA versionados
│   └── scoring_rules.py       # Reglas del lead scorer
│
├── schemas/
│   └── lead.py                 # Schema pydantic de los 36 campos
│
├── output/
│   ├── raw/                    # JSONs crudos de Apify
│   ├── results/                # CSVs y JSONs finales
│   └── checkpoints/            # Estado del run para reanudar
│
├── logs/
│   └── .gitkeep
│
└── tests/
    ├── test_maps_extractor.py
    ├── test_web_crawler.py
    ├── test_ai_extractor.py
    └── fixtures/               # Textos de ejemplo para tests sin gastar tokens
```

---

## Variables de Entorno Requeridas

```env
# Anthropic (activo por defecto)
ANTHROPIC_API_KEY=sk-ant-...

# OpenAI (descomentar si LLM_PROVIDER=openai)
# OPENAI_API_KEY=sk-...

# Selector de proveedor LLM: "anthropic" | "openai"
LLM_PROVIDER=anthropic
# LLM_MODEL=claude-3-haiku-20240307   # opcional, sobreescribe el modelo por defecto

# Apify
APIFY_API_TOKEN=apify_api_...

# Google Sheets
GOOGLE_SERVICE_ACCOUNT_JSON=path/to/service-account.json
GOOGLE_SPREADSHEET_ID=...

# Proxies (opcional pero recomendado para produccion)
PROXY_URL=http://user:pass@proxy-host:port

# Control de costos
MAX_COST_PER_RUN_USD=5.00

# Concurrencia
MAX_CONCURRENT_REQUESTS=10
MAX_REQUESTS_PER_SECOND=3
```

---

## Progreso General

| Fase   | Descripcion                     | Estado    |
| ------ | ------------------------------- | --------- |
| Fase 0 | Setup y fundamentos             | Completado |
| Fase 1 | Extractor Google Maps           | Completado |
| Fase 2 | Deep Crawler web                | Completado |
| Fase 3 | Motor IA (36 campos)            | Completado |
| Fase 4 | Enriquecimiento externo         | Completado |
| Fase 5 | Modulos Premium                 | Completado |
| Fase 6 | Pipeline completo + exportacion | Completado |
| Fase 7 | Hardening / Produccion          | Completado |
