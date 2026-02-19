# Fase 5 — Modulos Premium

> Validacion de Email · Lead Scoring · Icebreaker IA

---

## Resumen

La Fase 5 agrega tres modulos independientes que elevan la calidad de cada lead
antes de la exportacion final. Son opcionales por diseno: el pipeline los aplica
solo si estan habilitados, sin bloquear el flujo si alguno falla.

| Modulo          | Archivo                  | Campo en schema | Costo por lead      |
| --------------- | ------------------------ | --------------- | ------------------- |
| Email Validator | `src/email_validator.py` | `email_status`  | ~$0 (SMTP nativo)   |
| Lead Scorer     | `src/lead_scorer.py`     | `lead_score`    | $0 (reglas locales) |
| Icebreaker IA   | `src/icebreaker.py`      | `icebreaker`    | ~$0.00001 por lead  |

Tests: `tests/test_premium.py` — **24/24 OK** (todos con mocks, sin red ni IA real)

---

## 5a — Email Validator (`src/email_validator.py`)

### Que hace

Verifica si un email es entregable sin enviar ningun mensaje real.
El proceso tiene dos etapas en cascada:

```
email -> [1. Formato] -> [2. MX Lookup] -> [3. SMTP Probe] -> status
```

### Pipeline de verificacion

| Paso       | Mecanismo                              | Libreria         |
| ---------- | -------------------------------------- | ---------------- |
| Formato    | Chequea `@` y dominio con `.`          | stdlib           |
| MX Lookup  | Resuelve registros MX del dominio      | `dnspython`      |
| SMTP Probe | `EHLO + MAIL FROM + RCPT TO`, sin DATA | `smtplib` stdlib |

> El SMTP probe se conecta al servidor de correo real del dominio, pregunta
> si acepta ese destinatario, y **cierra la conexion antes del paso DATA**.
> El servidor remoto nunca recibe ningun correo.

### Valores de retorno

| Status       | Condicion                                        |
| ------------ | ------------------------------------------------ |
| `"verified"` | MX encontrado + SMTP respondio `250 OK`          |
| `"risky"`    | MX encontrado + SMTP no confirmo (timeout, 4xx)  |
| `"invalid"`  | Sin MX, formato invalido, o SMTP rechazo con 5xx |

### API publica

```python
from src.email_validator import verify_email

status = verify_email("carlos@fontaneriamartinez.es")
# -> "verified" | "risky" | "invalid"
```

### Dependencia

```
dnspython==2.6.1
```

Se instala con:

```bash
pip install dnspython==2.6.1
```

Si `dnspython` no esta instalado, el modulo salta el MX lookup y devuelve
`"invalid"` para cualquier email (sin lanzar excepciones).

### Notas de uso en produccion

- El puerto 25 SMTP puede estar bloqueado en algunos ISPs y entornos cloud
  (DigitalOcean, AWS EC2, etc.). En ese caso todos los probes devuelven `"risky"`.
- Servidores con **catch-all** (aceptan cualquier destinatario) son detectados
  como `"verified"` incluso si el email no existe — es una limitacion conocida
  del protocolo SMTP que afecta a todas las herramientas de verificacion.
- Para produccion a escala, considera servicios como ZeroBounce o Hunter.io
  para verificacion en lotes con manejo de catch-all.

---

## 5b — Lead Scorer (`src/lead_scorer.py`)

### Que hace

Asigna un puntaje **1 a 100** a cada lead en funcion de cuantos campos
criticos se pudieron completar. Un puntaje alto significa un lead mas
accionable: mas datos disponibles para personalizar el outreach.

### Tabla de pesos (suma = 100)

| Campo              | Puntos  | Razon                              |
| ------------------ | ------- | ---------------------------------- |
| `email_general`    | 15      | Canal de contacto principal        |
| `email_personal`   | 12      | Email del dueno = contacto directo |
| `nombre_dueno`     | 10      | Permite personalizar el mensaje    |
| `telefono`         | 8       | Canal alternativo                  |
| `linkedin_dueno`   | 7       | Perfil profesional verificable     |
| `cargo_dueno`      | 5       | Contexto del decisor               |
| `nombre_comercial` | 5       | Identidad basica                   |
| `categoria`        | 5       | Segmentacion por industria         |
| `servicios`        | 5       | Contexto para personalizar pitch   |
| `sitio_web`        | 5       | Presencia digital verificable      |
| `linkedin_empresa` | 4       | Presencia corporativa              |
| `horarios`         | 4       | Señal de negocio activo            |
| `facebook`         | 3       | Presencia social basica            |
| `instagram`        | 3       | Presencia social visual            |
| `calificacion`     | 3       | Reputacion Google Maps             |
| `num_resenas`      | 3       | Volumen de actividad               |
| `email_status`     | 3       | Bonus: email verificado por SMTP   |
| **Total**          | **100** |                                    |

### Reglas especiales

- `email_status` solo suma puntos si el valor es `"verified"`. Los estados
  `"risky"` e `"invalid"` no aportan puntos de bonus.
- El resultado minimo siempre es **1** (nunca 0), incluso si el lead esta vacio.
- Las listas vacias `[]` cuentan como `None`.

### API publica

```python
from src.lead_scorer import score_lead

score = score_lead(lead)   # int entre 1 y 100
# LEAD_FULL con email + dueno + email_status=verified -> ~96
# Lead con solo nombre_comercial                      ->  ~5
# LeadSchema() vacio                                  ->   1
```

### Como ajustar los pesos

Edita la lista `_WEIGHTS` en `src/lead_scorer.py`. Asegurate de que la suma
siempre sea 100. El test `test_score_max_table_is_100` falla si la suma cambia.

---

## 5c — Icebreaker IA (`src/icebreaker.py`)

### Que hace

Genera la **primera linea personalizada** de un email de prospeccion fria,
usando el perfil completo del negocio como contexto para el modelo LLM.

El objetivo es evitar frases genericas y producir una apertura que demuestre
investigacion real sobre ese negocio especifico.

**Ejemplo de output:**

```
"Vi que Clinica Lopez acumula 4.8 estrellas con mas de 300 resenas en
Barcelona gracias a sus implantes dentales — es exactamente el tipo de
reputacion que queremos escalar en redes."
```

### Flujo interno

```
LeadSchema
   |
   |- nombre, categoria, ciudad
   |- servicios (max 5)
   |- nombre_dueno, calificacion, num_resenas
   |- tecnologias_detectadas / sitio_web
   |
build_icebreaker_prompt()
   |
LLM (OpenAI / Anthropic)
   |
   |- Responde {"valor": "<icebreaker>"}
   |
strip comillas externas
   |
lead.icebreaker = resultado
```

### Prompt de sistema

El prompt (`ICEBREAKER_SYSTEM` en `config/prompts.py`) instruye al modelo:

- Escribir **una sola frase** (max 2 lineas)
- Mencionar algo **especifico y concreto** del negocio
- Tono **profesional pero cercano**
- Prohibido: frases de apertura genericas, mencionar que es IA

### API publica

```python
from src.icebreaker import generate_icebreaker

line = generate_icebreaker(lead)
# -> str   si se genero correctamente
# -> None  si el lead no tiene nombre o la IA fallo
```

### Consideraciones de costo

El icebreaker hace una llamada adicional al LLM por cada lead que procesa.
El prompt es intencionalmente compacto (< 200 tokens de entrada):

| Modelo         | Costo estimado por icebreaker |
| -------------- | ----------------------------- |
| GPT-4o-mini    | ~$0.000008 USD                |
| Claude 3 Haiku | ~$0.000010 USD                |

Para un batch de 1,000 leads: **~$0.008 - $0.010 adicionales**.

### Fallbacks

| Condicion                   | Comportamiento                     |
| --------------------------- | ---------------------------------- |
| Lead sin `nombre_comercial` | Usa `nombre_legal` si existe       |
| Ambos nombres nulos         | Retorna `None`, no llama a la IA   |
| IA devuelve vacio o error   | Retorna `None`, no lanza excepcion |

---

## Campos nuevos en LeadSchema

Los tres modulos escriben en campos ya definidos en `schemas/lead.py`
desde el inicio del proyecto:

```python
# ── Campos Premium (Fase 5) ───────────────────────────────────────────
email_status: Optional[str] = None   # "verified" | "risky" | "invalid"
lead_score:   Optional[int] = None   # 1-100
icebreaker:   Optional[str] = None   # primera linea del email de ventas
```

---

## Tests

Archivo: `tests/test_premium.py`

```
24 tests  /  3 modulos  /  0 llamadas reales (mocks)
```

| Modulo          | Tests | Cubre                                                |
| --------------- | ----- | ---------------------------------------------------- |
| email_validator | 9     | formato, sin MX, SMTP 250/550/timeout, sin dnspython |
| lead_scorer     | 7     | tabla 100pts, lead full/minimal/vacio, rangos        |
| icebreaker      | 8     | texto, limpieza comillas, sin nombre, vacio, prompt  |

Ejecutar:

```bash
python tests/test_premium.py
```

---

## Integracion con el pipeline

Los tres modulos se aplican en orden despues de la Fase 4 (enriquecimiento):

```python
# En pipeline.py (Fase 6)
from src.email_validator import verify_email
from src.lead_scorer     import score_lead
from src.icebreaker      import generate_icebreaker

# 1. Verificar email
if lead.email_general:
    lead.email_status = verify_email(lead.email_general)
elif lead.email_personal:
    lead.email_status = verify_email(lead.email_personal)

# 2. Calcular score (ya con email_status incluido)
lead.lead_score = score_lead(lead)

# 3. Generar icebreaker (solo si score >= umbral)
if lead.lead_score >= 30:
    lead.icebreaker = generate_icebreaker(lead)
```

---

## Estructura de archivos (Fase 5)

```
src/
    email_validator.py   # MX lookup + SMTP probe
    lead_scorer.py       # Scoring 1-100 por pesos
    icebreaker.py        # Apertura personalizada con IA

config/
    prompts.py           # + ICEBREAKER_SYSTEM, ICEBREAKER_USER_TEMPLATE
                         #   build_icebreaker_prompt()

tests/
    test_premium.py      # 24 tests con mocks

requirements.txt         # + dnspython==2.6.1
```
