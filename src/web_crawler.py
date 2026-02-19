"""
Fase 2 -- Deep Crawler de Sitios Web

Dado el sitio web de un negocio:
1. Descarga la homepage
2. Detecta subpaginas con alta densidad de datos (/about, /team, /contact, etc.)
3. Descarga hasta 3 subpaginas prioritarias
4. Retorna texto limpio listo para enviar a la IA

Uso:
    import asyncio
    from src.web_crawler import crawl_business_site
    text = asyncio.run(crawl_business_site("https://clinicalopez.es"))
"""

import asyncio
import logging
import re
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from config import settings

logger = logging.getLogger(__name__)

# ── Configuracion ─────────────────────────────────────────────────────────────

# Slugs ordenados por prioridad (indice 0 = mayor prioridad)
PRIORITY_SLUGS = [
    "/contact",
    "/contacto",
    "/contactanos",
    "/about",
    "/about-us",
    "/nosotros",
    "/sobre-nosotros",
    "/quienes-somos",
    "/team",
    "/equipo",
    "/our-team",
    "/nuestro-equipo",
    "/staff",
    "/personal",
    "/people",
    "/empresa",
    "/company",
]

# Tags que se eliminan antes de extraer el texto
REMOVE_TAGS = [
    "script", "style", "nav", "header", "footer",
    "meta", "link", "aside", "iframe", "noscript",
]

MAX_TEXT_CHARS = 8000   # limite para controlar tokens en la IA
MAX_SUBPAGES   = 3      # maximo de subpaginas a crawlear por negocio
MAX_RETRIES    = 3
RETRY_DELAYS   = [1, 2, 4]  # segundos entre reintentos

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


# ── Utilidades de texto ───────────────────────────────────────────────────────

def html_to_text(html: str) -> str:
    """
    Convierte HTML a texto plano limpio.
    Elimina scripts, estilos, nav, header, footer y normaliza espacios.
    Trunca a MAX_TEXT_CHARS para controlar costos de tokens.
    """
    soup = BeautifulSoup(html, "lxml")

    for tag in REMOVE_TAGS:
        for el in soup.find_all(tag):
            el.decompose()

    text = soup.get_text(separator=" ")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TEXT_CHARS]


def discover_priority_urls(base_url: str, html: str) -> list[str]:
    """
    Analiza el HTML de la homepage y detecta subpaginas relevantes.

    Solo incluye URLs del mismo dominio que coincidan con PRIORITY_SLUGS.
    Retorna lista ordenada de mayor a menor prioridad.
    """
    parsed_base = urlparse(base_url)
    base_root   = f"{parsed_base.scheme}://{parsed_base.netloc}"

    soup      = BeautifulSoup(html, "lxml")
    found     = []
    seen      = set()

    for a in soup.find_all("a", href=True):
        raw_href = a["href"].strip()
        full_url = urljoin(base_root, raw_href)
        parsed   = urlparse(full_url)

        # Solo mismo dominio
        if parsed.netloc != parsed_base.netloc:
            continue

        path = parsed.path.lower().rstrip("/")

        for priority, slug in enumerate(PRIORITY_SLUGS):
            if path == slug or path.endswith(slug):
                if full_url not in seen:
                    seen.add(full_url)
                    found.append((priority, full_url))
                break

    found.sort(key=lambda x: x[0])
    return [url for _, url in found]


# ── Fetcher asincrono ─────────────────────────────────────────────────────────

async def fetch_page(url: str, client: httpx.AsyncClient) -> Optional[str]:
    """
    Descarga una pagina con reintentos automaticos.

    Maneja: timeout, redirect, SSL error, 404, 5xx.
    Retorna el HTML como string, o None si es inaccesible.
    """
    for attempt in range(MAX_RETRIES):
        try:
            response = await client.get(url, timeout=10)

            if response.status_code == 200:
                return response.text

            if response.status_code == 404:
                logger.debug(f"404: {url}")
                return None

            # 5xx u otros: reintentar
            logger.debug(f"HTTP {response.status_code} en {url} (intento {attempt + 1})")

        except httpx.TimeoutException:
            logger.debug(f"Timeout en {url} (intento {attempt + 1})")

        except httpx.ConnectError as e:
            err_msg = str(e).lower()
            if "ssl" in err_msg or "certificate" in err_msg or "tls" in err_msg:
                # Reintentar sin verificacion SSL (sitios con cert caducado)
                logger.debug(f"SSL error en {url}, reintentando sin verificacion")
                try:
                    async with httpx.AsyncClient(verify=False, follow_redirects=True) as nc:
                        r = await nc.get(url, timeout=10)
                        if r.status_code == 200:
                            return r.text
                except Exception:
                    pass
                return None
            logger.debug(f"Conexion rechazada: {url}")
            return None

        except Exception as e:
            logger.debug(f"Error inesperado en {url}: {e}")
            return None

        if attempt < MAX_RETRIES - 1:
            await asyncio.sleep(RETRY_DELAYS[attempt])

    return None


# ── Funcion principal ─────────────────────────────────────────────────────────

async def crawl_business_site(base_url: str) -> str:
    """
    Crawlea el sitio web de un negocio y retorna texto limpio para la IA.

    Proceso:
        1. Descarga la homepage
        2. Detecta hasta MAX_SUBPAGES subpaginas prioritarias
        3. Las descarga en paralelo
        4. Concatena y retorna texto limpio de todas las paginas

    Args:
        base_url: URL del sitio web del negocio (de Google Maps)

    Returns:
        Texto plano concatenado de todas las paginas relevantes.
        String vacio si el sitio es inaccesible.
    """
    if not base_url:
        return ""

    if not base_url.startswith(("http://", "https://")):
        base_url = "https://" + base_url

    client_kwargs: dict = {
        "follow_redirects": True,
        "timeout": 15,
        "headers": {"User-Agent": _USER_AGENT},
    }
    if settings.PROXY_URL:
        client_kwargs["proxy"] = settings.PROXY_URL

    texts: list[str] = []

    async with httpx.AsyncClient(**client_kwargs) as client:

        semaphore = asyncio.Semaphore(settings.MAX_REQUESTS_PER_SECOND)

        async def fetch_limited(url: str) -> Optional[str]:
            async with semaphore:
                return await fetch_page(url, client)

        # 1. Homepage
        logger.info(f"Crawling homepage: {base_url}")
        homepage_html = await fetch_limited(base_url)

        if not homepage_html:
            logger.warning(f"Homepage inaccesible: {base_url}")
            return ""

        homepage_text = html_to_text(homepage_html)
        texts.append(f"[HOMEPAGE]\n{homepage_text}")

        # 2. Descubrir subpaginas prioritarias
        priority_urls = discover_priority_urls(base_url, homepage_html)
        pages_to_fetch = priority_urls[:MAX_SUBPAGES]
        logger.info(
            f"Subpaginas detectadas: {len(priority_urls)} | "
            f"Crawleando: {pages_to_fetch}"
        )

        # 3. Crawl paralelo de subpaginas
        if pages_to_fetch:
            results = await asyncio.gather(
                *[fetch_limited(u) for u in pages_to_fetch]
            )
            for url, html in zip(pages_to_fetch, results):
                if html:
                    label = urlparse(url).path.strip("/").upper() or "PAGE"
                    page_text = html_to_text(html)
                    texts.append(f"[{label}]\n{page_text}")
                    logger.debug(f"OK: {url} ({len(page_text)} chars)")

    combined = "\n\n".join(texts)
    logger.info(
        f"Crawl completado: {len(combined)} chars | "
        f"{len(texts)} paginas crawleadas"
    )
    return combined
