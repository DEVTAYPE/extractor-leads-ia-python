"""
Prompts de extraccion para el motor de IA.
Versionados aqui para poder ajustarlos sin tocar el codigo de extraccion.
"""

# ── Prompt de sistema ─────────────────────────────────────────────────────────
EXTRACTION_SYSTEM = """\
Eres un extractor de datos estructurados para un CRM de ventas B2B local.
Se te dara texto extraido del sitio web de un negocio.
Tu unica tarea es extraer los datos solicitados y devolverlos como JSON valido.

REGLAS ESTRICTAS:
- Responde SOLO con el objeto JSON. Sin explicaciones, sin markdown, sin ```json.
- Si un dato NO aparece en el texto, usa null. NUNCA inventes ni supongas datos.
- Los emails deben contener @ y un dominio valido. Si no cumple, usa null.
- Los URLs de redes sociales deben ser URLs completas (https://...). Si solo ves "@usuario", infiere la URL completa de la plataforma correspondiente.
- Para "nombre_dueno" extrae el nombre de la persona que es dueno, fundador, director o gerente general. No uses nombres de empleados comunes.
- Para "servicios" y "tecnologias_detectadas" devuelve arrays de strings, max 8 items.
- Para "horarios" devuelve un string legible, ej: "Lun-Vie 9:00-18:00".
"""

# ── Prompt de usuario (template) ─────────────────────────────────────────────
EXTRACTION_USER_TEMPLATE = """\
Extrae los datos del siguiente texto del sitio web de un negocio y devuelve el JSON con esta estructura exacta:

{{
  "nombre_legal": null,
  "nombre_comercial": null,
  "categoria": null,
  "email_general": null,
  "email_personal": null,
  "telefono": null,
  "url_formulario_contacto": null,
  "nombre_dueno": null,
  "cargo_dueno": null,
  "linkedin_dueno": null,
  "perfiles_equipo": null,
  "facebook": null,
  "instagram": null,
  "linkedin_empresa": null,
  "tiktok": null,
  "youtube": null,
  "horarios": null,
  "servicios": null,
  "tecnologias_detectadas": null
}}

TEXTO DEL SITIO WEB:
---
{text}
---

Responde SOLO con el JSON. Usa null para los campos que no encuentres.
"""


def build_user_prompt(text: str) -> str:
    """Inserta el texto del negocio en el template del prompt."""
    # Limite de seguridad: no enviar mas de 6000 chars al modelo
    # (el crawler ya trunca a 8000, pero dejamos margen para el prompt)
    truncated = text[:6000]
    return EXTRACTION_USER_TEMPLATE.format(text=truncated)


# ── Prompts de enriquecimiento (Fase 4) ───────────────────────────────────────

ENRICHMENT_SYSTEM = """\
Eres un extractor de datos preciso. Se te dara texto de resultados de busqueda
sobre un negocio. Tu tarea es encontrar SOLO el campo solicitado y devolverlo
como JSON con una unica clave.

REGLAS:
- Responde SOLO con el JSON. Sin markdown, sin explicaciones.
- Si el dato NO esta claramente en el texto, devuelve {"valor": null}.
- NUNCA inventes datos. Solo extrae lo que esta explicitamente en el texto.
- Para emails: debe contener @ y dominio valido.
- Para nombres: debe ser un nombre de persona real (no un cargo generico).
"""

ENRICHMENT_USER_TEMPLATE = """\
Del siguiente texto de resultados de busqueda, extrae el campo: "{field_label}"

Devuelve exactamente este JSON:
{{"valor": <valor encontrado o null>}}

TEXTO DE BUSQUEDA:
---
{snippets}
---

Responde SOLO con el JSON.
"""


def build_enrichment_prompt(snippets: str, field_label: str) -> str:
    """
    Genera el prompt para extraer un campo especifico desde snippets de busqueda.

    Args:
        snippets:    Texto concatenado de los resultados de DuckDuckGo.
        field_label: Descripcion humana del campo buscado, ej: "email de contacto".
    """
    return ENRICHMENT_USER_TEMPLATE.format(
        snippets=snippets[:3000],
        field_label=field_label,
    )


# ── Prompts de icebreaker (Fase 5) ────────────────────────────────────────────

ICEBREAKER_SYSTEM = """\
Eres un experto en copywriting B2B y ventas consultivas.
Tu tarea es escribir la PRIMERA LINEA de un email de prospeccion fria,
personalizada para el negocio descrito.

REGLAS ESTRICTAS:
- Escribe UNA SOLA frase (max 2 lineas).
- La frase debe ser especifica al negocio: menciona algo concreto (un servicio, logro, detalle real).
- Tono: profesional pero cercano. No agresivo ni demasiado formal.
- NO uses: "Espero que este email te encuentre bien", "Me pongo en contacto", ni frases genericas.
- NO menciones que eres IA ni que usas automatizacion.
- Responde SOLO con el texto del icebreaker. Sin comillas, sin explicaciones.
"""

ICEBREAKER_USER_TEMPLATE = """\
Escribe la primera linea de un email de prospeccion para este negocio:

Negocio: {nombre}
Categoria: {categoria}
Ciudad: {ciudad}
Servicios: {servicios}
Dueno/Director: {nombre_dueno}
Calificacion Google: {calificacion} ({num_resenas} resenas)
Detalle adicional: {detalle}

Recuerda: UNA sola frase, especifica, personalizada. Solo el texto.
"""


def build_icebreaker_prompt(
    nombre: str,
    categoria: str = "",
    ciudad: str = "",
    servicios: str = "",
    nombre_dueno: str = "",
    calificacion: str = "",
    num_resenas: str = "",
    detalle: str = "",
) -> str:
    """
    Genera el prompt para crear una primera linea de email personalizada.

    Args:
        nombre:       Nombre comercial del negocio.
        categoria:    Tipo de negocio (ej: "Clinica Dental").
        ciudad:       Ciudad del negocio.
        servicios:    Servicios principales separados por coma.
        nombre_dueno: Nombre del dueno o director (si se conoce).
        calificacion: Nota en Google Maps (ej: "4.8").
        num_resenas:  Numero de resenas en Google.
        detalle:      Cualquier dato adicional relevante del sitio web.

    Returns:
        String con el prompt listo para enviar al modelo.
    """
    return ICEBREAKER_USER_TEMPLATE.format(
        nombre=nombre or "Desconocido",
        categoria=categoria or "No especificada",
        ciudad=ciudad or "No especificada",
        servicios=servicios or "No especificados",
        nombre_dueno=nombre_dueno or "No disponible",
        calificacion=calificacion or "No disponible",
        num_resenas=num_resenas or "0",
        detalle=detalle or "Ninguno",
    )
