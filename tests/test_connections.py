"""
Fase 0 — Prueba de conexiones a todas las APIs.
Ejecutar: python tests/test_connections.py
"""

import asyncio
import sys
import os

# Asegura que el root del proyecto este en el path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings

PASS = "[OK]"
FAIL = "[FAIL]"


# ── OpenAI ────────────────────────────────────────────────────────────────────
def test_openai():
    if not settings.OPENAI_API_KEY:
        print(f"  {FAIL} OpenAI — OPENAI_API_KEY no esta definida en .env")
        return False
    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "Responde solo: OK"}],
            max_tokens=5,
        )
        reply = response.choices[0].message.content.strip()
        print(f"  {PASS} OpenAI (gpt-4o-mini) — respuesta: '{reply}'")
        return True
    except Exception as e:
        print(f"  {FAIL} OpenAI — {e}")
        return False


# ── Anthropic ────────────────────────────────────────────────────────────────
def test_anthropic():
    if not settings.ANTHROPIC_API_KEY:
        print(f"  {FAIL} Anthropic — ANTHROPIC_API_KEY no esta definida en .env (omitido, no es el provider activo)")
        return None  # No es error si no se usa
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        message = client.messages.create(
            model="claude-3-haiku-20240307",
            max_tokens=5,
            messages=[{"role": "user", "content": "Responde solo: OK"}],
        )
        reply = message.content[0].text.strip()
        print(f"  {PASS} Anthropic (claude-3-haiku) — respuesta: '{reply}'")
        return True
    except Exception as e:
        print(f"  {FAIL} Anthropic — {e}")
        return False


# ── Apify ─────────────────────────────────────────────────────────────────────
def test_apify():
    if not settings.APIFY_API_TOKEN:
        print(f"  {FAIL} Apify — APIFY_API_TOKEN no esta definida en .env")
        return False
    try:
        import httpx
        response = httpx.get(
            "https://api.apify.com/v2/users/me",
            headers={"Authorization": f"Bearer {settings.APIFY_API_TOKEN}"},
            timeout=10,
        )
        if response.status_code == 200:
            username = response.json().get("data", {}).get("username", "?")
            print(f"  {PASS} Apify — conectado como '{username}'")
            return True
        else:
            print(f"  {FAIL} Apify — HTTP {response.status_code}: {response.text[:100]}")
            return False
    except Exception as e:
        print(f"  {FAIL} Apify — {e}")
        return False


# ── Google Sheets ─────────────────────────────────────────────────────────────
def test_google_sheets():
    if not settings.GOOGLE_SERVICE_ACCOUNT_JSON or not os.path.exists(settings.GOOGLE_SERVICE_ACCOUNT_JSON):
        print(f"  {FAIL} Google Sheets — archivo service account no encontrado en '{settings.GOOGLE_SERVICE_ACCOUNT_JSON}'")
        return False
    if not settings.GOOGLE_SPREADSHEET_ID:
        print(f"  {FAIL} Google Sheets — GOOGLE_SPREADSHEET_ID no esta definida en .env")
        return False
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        scopes = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_file(settings.GOOGLE_SERVICE_ACCOUNT_JSON, scopes=scopes)
        client = gspread.authorize(creds)
        sheet = client.open_by_key(settings.GOOGLE_SPREADSHEET_ID)
        print(f"  {PASS} Google Sheets — conectado a '{sheet.title}'")
        return True
    except Exception as e:
        print(f"  {FAIL} Google Sheets — {e}")
        return False


# ── Main ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n=== LocalNexus — Prueba de Conexiones (Fase 0) ===")
    print(f"  Provider LLM activo: {settings.LLM_PROVIDER.upper()} ({settings.LLM_MODEL})\n")

    results = {}

    print("1. LLM Provider activo:")
    if settings.LLM_PROVIDER == "openai":
        results["openai"] = test_openai()
    else:
        results["anthropic"] = test_anthropic()

    print("\n2. Apify:")
    results["apify"] = test_apify()

    print("\n3. Google Sheets:")
    results["gsheets"] = test_google_sheets()

    # Resumen
    print("\n---------------------------------------------")
    failed = [k for k, v in results.items() if v is False]
    if not failed:
        print("  Todas las conexiones OK. Puedes continuar a Fase 1.")
    else:
        print(f"  Conexiones con error: {', '.join(failed)}")
        print("  Revisa tu archivo .env y vuelve a ejecutar.")
    print("")
