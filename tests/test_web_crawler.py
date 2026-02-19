"""
Tests de Fase 2 -- web_crawler.py
Corre sin hacer peticiones HTTP reales (HTML mock + httpx mock).

Ejecutar: python tests/test_web_crawler.py
"""

import asyncio
import sys
import os
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.web_crawler import (
    html_to_text,
    discover_priority_urls,
    crawl_business_site,
    MAX_TEXT_CHARS,
)

PASS = "[OK]"
FAIL = "[FAIL]"

# ── Fixtures ──────────────────────────────────────────────────────────────────

HOMEPAGE_HTML = """
<!DOCTYPE html>
<html>
  <head><title>Clinica Dental Lopez</title></head>
  <body>
    <nav><a href="/">Inicio</a> | <a href="/servicios">Servicios</a></nav>
    <header><h1>Clinica Dental Lopez</h1></header>
    <main>
      <p>Somos una clinica dental en Madrid. Mas de 20 anos de experiencia.</p>
      <p>Contactenos: info@clinicalopez.es | +34 912 345 678</p>
    </main>
    <footer>
      <a href="/contacto">Contacto</a>
      <a href="/nosotros">Nosotros</a>
      <a href="/equipo">Nuestro Equipo</a>
      <a href="/servicios">Servicios</a>
      <a href="https://otroweb.com/pagina">Enlace Externo</a>
    </footer>
    <script>console.log("analytics")</script>
    <style>body { color: red; }</style>
    <aside>Publicidad</aside>
  </body>
</html>
"""

CONTACT_HTML = """
<html><body>
  <main>
    <h2>Contacto</h2>
    <p>Director: Dr. Carlos Lopez Perez</p>
    <p>Email: carlos@clinicalopez.es</p>
    <p>Telefono: +34 912 345 678</p>
  </main>
</body></html>
"""


# ── Tests de html_to_text ─────────────────────────────────────────────────────

def test_html_to_text_removes_noise():
    """Elimina scripts, estilos, nav, aside y conserva el contenido principal."""
    text = html_to_text(HOMEPAGE_HTML)

    assert "console.log"        not in text, "Script no fue removido"
    assert "color: red"         not in text, "Style no fue removida"
    assert "Publicidad"         not in text, "Aside no fue removido"
    assert "Clinica Dental"     in text,     "Contenido principal desaparecio"
    assert "20 anos"            in text,     "Texto del body desaparecio"
    assert "info@clinicalopez"  in text,     "Email de contacto desaparecio"

    print(f"  {PASS} html_to_text elimina ruido (script/style/nav/aside)")


def test_html_to_text_no_double_spaces():
    """El texto resultante no contiene espacios dobles ni consecutivos."""
    text = html_to_text(HOMEPAGE_HTML)
    assert "  " not in text, f"Espacios dobles encontrados en: {text[:200]}"
    print(f"  {PASS} html_to_text normaliza espacios")


def test_html_to_text_max_length():
    """El texto se trunca a MAX_TEXT_CHARS para controlar tokens."""
    long_html = "<html><body>" + ("Palabra " * 5000) + "</body></html>"
    text = html_to_text(long_html)
    assert len(text) <= MAX_TEXT_CHARS, f"Texto excede limite: {len(text)} chars"
    print(f"  {PASS} html_to_text trunca a max {MAX_TEXT_CHARS} chars ({len(text)} chars)")


def test_html_to_text_empty_html():
    """No rompe con HTML vacio."""
    text = html_to_text("<html><body></body></html>")
    assert isinstance(text, str)
    print(f"  {PASS} html_to_text maneja HTML vacio sin error")


# ── Tests de discover_priority_urls ──────────────────────────────────────────

def test_discover_filters_external_domains():
    """Solo retorna URLs del mismo dominio."""
    urls = discover_priority_urls("https://clinicalopez.es", HOMEPAGE_HTML)
    for url in urls:
        assert "clinicalopez.es" in url, f"URL externa colada: {url}"
    assert not any("otroweb.com" in u for u in urls), "URL externa no fue filtrada"
    print(f"  {PASS} discover_priority_urls filtra dominios externos")


def test_discover_finds_priority_pages():
    """Detecta /contacto, /nosotros, /equipo correctamente."""
    urls = discover_priority_urls("https://clinicalopez.es", HOMEPAGE_HTML)
    paths = [url.split("clinicalopez.es")[-1] for url in urls]

    assert any("contacto" in p for p in paths), f"No encontro /contacto en: {paths}"
    assert any("nosotros" in p for p in paths), f"No encontro /nosotros en: {paths}"
    assert any("equipo"   in p for p in paths), f"No encontro /equipo en: {paths}"
    print(f"  {PASS} discover_priority_urls detecta: {paths}")


def test_discover_contact_before_nosotros():
    """/contacto debe salir antes que /nosotros (mayor prioridad)."""
    urls = discover_priority_urls("https://clinicalopez.es", HOMEPAGE_HTML)
    paths = [url.split("clinicalopez.es")[-1] for url in urls]

    idx_contact  = next((i for i, p in enumerate(paths) if "contacto" in p), None)
    idx_nosotros = next((i for i, p in enumerate(paths) if "nosotros" in p), None)

    assert idx_contact is not None and idx_nosotros is not None
    assert idx_contact < idx_nosotros, (
        f"/contacto (idx {idx_contact}) deberia estar antes que /nosotros (idx {idx_nosotros})"
    )
    print(f"  {PASS} discover_priority_urls ordena: /contacto antes que /nosotros")


def test_discover_empty_html():
    """Retorna lista vacia para HTML sin links."""
    urls = discover_priority_urls("https://example.com", "<html><body>Sin links</body></html>")
    assert urls == [], f"Deberia retornar [] para HTML sin links: {urls}"
    print(f"  {PASS} discover_priority_urls retorna [] para HTML sin links")


def test_discover_ignores_non_priority_links():
    """/servicios no es una URL prioritaria y no debe aparecer."""
    urls = discover_priority_urls("https://clinicalopez.es", HOMEPAGE_HTML)
    paths = [url.split("clinicalopez.es")[-1] for url in urls]
    assert not any("servicios" in p for p in paths), f"/servicios no deberia estar: {paths}"
    print(f"  {PASS} discover_priority_urls ignora /servicios (no es prioritaria)")


# ── Test de crawl_business_site (mock HTTP) ───────────────────────────────────

def test_crawl_business_site_with_mock():
    """
    Verifica el flujo completo del crawl usando respuestas HTTP mockeadas.
    No hace peticiones reales.
    """
    async def run():
        mock_response_home    = MagicMock(status_code=200, text=HOMEPAGE_HTML)
        mock_response_contact = MagicMock(status_code=200, text=CONTACT_HTML)
        mock_response_404     = MagicMock(status_code=404, text="")

        call_count = {"n": 0}

        async def mock_get(url, **kwargs):
            call_count["n"] += 1
            if "contacto" in url:
                return mock_response_contact
            if "nosotros" in url or "equipo" in url:
                return mock_response_404
            return mock_response_home

        with patch("httpx.AsyncClient") as MockClient:
            mock_client              = AsyncMock()
            mock_client.get          = mock_get
            mock_client.__aenter__   = AsyncMock(return_value=mock_client)
            mock_client.__aexit__    = AsyncMock(return_value=None)
            MockClient.return_value  = mock_client

            result = await crawl_business_site("https://clinicalopez.es")

        return result

    result = asyncio.run(run())

    assert "[HOMEPAGE]"         in result, "Falta seccion HOMEPAGE en el resultado"
    assert "Clinica Dental"     in result, "Contenido de homepage no esta en resultado"
    assert "Dr. Carlos"         in result, "Contenido de /contacto no esta en resultado"
    assert "carlos@clinicalopez" in result, "Email del dono no esta en resultado"

    print(f"  {PASS} crawl_business_site combina homepage + subpaginas ({len(result)} chars)")


def test_crawl_returns_empty_for_inaccessible_site():
    """Retorna string vacio si la homepage es inaccesible."""
    async def run():
        with patch("httpx.AsyncClient") as MockClient:
            mock_client            = AsyncMock()
            mock_client.get        = AsyncMock(side_effect=Exception("Connection refused"))
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__  = AsyncMock(return_value=None)
            MockClient.return_value = mock_client
            return await crawl_business_site("https://sitio-inexistente.com")

    result = asyncio.run(run())
    assert result == "", f"Deberia retornar '' para sitio inaccesible: '{result[:50]}'"
    print(f"  {PASS} crawl_business_site retorna '' para sitio inaccesible")


def test_crawl_handles_empty_url():
    """No rompe con URL vacia."""
    result = asyncio.run(crawl_business_site(""))
    assert result == "", f"Deberia retornar '' para URL vacia: '{result}'"
    print(f"  {PASS} crawl_business_site maneja URL vacia sin error")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n=== LocalNexus - Tests Fase 2: web_crawler ===\n")

    tests = [
        test_html_to_text_removes_noise,
        test_html_to_text_no_double_spaces,
        test_html_to_text_max_length,
        test_html_to_text_empty_html,
        test_discover_filters_external_domains,
        test_discover_finds_priority_pages,
        test_discover_contact_before_nosotros,
        test_discover_empty_html,
        test_discover_ignores_non_priority_links,
        test_crawl_business_site_with_mock,
        test_crawl_returns_empty_for_inaccessible_site,
        test_crawl_handles_empty_url,
    ]

    failed = []
    for t in tests:
        try:
            t()
        except Exception as e:
            print(f"  {FAIL} {t.__name__} - {e}")
            failed.append(t.__name__)

    print(f"\n---------------------------------------------")
    if not failed:
        print("  Todos los tests OK. Fase 2 lista para crawl real.")
    else:
        print(f"  Tests fallidos: {', '.join(failed)}")
    print("")
