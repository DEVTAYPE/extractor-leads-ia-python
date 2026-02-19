"""
Fase 5 -- Verificacion de Email (Premium)

Verifica si una direccion de email es entregable sin enviar ningun mensaje real.
Pipeline de verificacion en dos pasos:
  1. MX lookup  — confirma que el dominio tiene servidor de correo
  2. SMTP probe — simula una entrega y lee el codigo de respuesta del servidor

Uso:
    from src.email_validator import verify_email
    status = verify_email("carlos@fontaneriamartinez.es")
    # Retorna: "verified" | "risky" | "invalid"
"""

import logging
import smtplib
import socket

logger = logging.getLogger(__name__)

# Correo ficticio para el SMTP handshake (no se envia nada real)
_PROBE_SENDER = "probe@localnexus-check.invalid"

# Timeout en segundos para la conexion SMTP
_SMTP_TIMEOUT = 10


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_mx_host(domain: str) -> str | None:
    """
    Retorna el MX host de mayor prioridad para el dominio dado.
    Retorna None si no hay registros MX o si dns no está disponible.
    """
    try:
        import dns.resolver
        answers = dns.resolver.resolve(domain, "MX")
        # Ordenar por prioridad (menor numero = mayor prioridad)
        mx_records = sorted(answers, key=lambda r: r.preference)
        return str(mx_records[0].exchange).rstrip(".")
    except ImportError:
        logger.debug("dnspython no instalado, saltando MX lookup")
        return None
    except Exception as e:
        logger.debug(f"MX lookup fallido para '{domain}': {e}")
        return None


def _smtp_probe(mx_host: str, email: str) -> str:
    """
    Realiza un SMTP handshake hasta RCPT TO y lee la respuesta del servidor.

    Devuelve:
        "verified"  — el servidor acepto el destinatario (250)
        "risky"     — el servidor respondio pero no confirmo (4xx, catch-all)
        "invalid"   — el servidor rechazo explicitamente al destinatario (5xx)

    IMPORTANTE: la conexion se cierra despues del RCPT TO, no se envia ningun email.
    """
    try:
        with smtplib.SMTP(timeout=_SMTP_TIMEOUT) as smtp:
            smtp.connect(mx_host, 25)
            smtp.ehlo_or_helo_if_needed()
            smtp.mail(_PROBE_SENDER)
            code, _ = smtp.rcpt(email)

            if code == 250:
                return "verified"
            elif 400 <= code < 500:
                return "risky"
            else:
                return "invalid"

    except smtplib.SMTPConnectError:
        logger.debug(f"SMTP: no se pudo conectar a {mx_host}:25")
        return "risky"
    except smtplib.SMTPServerDisconnected:
        logger.debug(f"SMTP: servidor desconectado en {mx_host}")
        return "risky"
    except (socket.timeout, TimeoutError):
        logger.debug(f"SMTP: timeout conectando a {mx_host}")
        return "risky"
    except Exception as e:
        logger.debug(f"SMTP probe error en {mx_host}: {e}")
        return "risky"


# ── Funcion publica ───────────────────────────────────────────────────────────

def verify_email(email: str) -> str:
    """
    Verifica la entregabilidad de un email.

    Pipeline:
        1. Validacion de formato basico (@, dominio)
        2. MX lookup del dominio
        3. SMTP probe (EHLO + MAIL FROM + RCPT TO)

    Args:
        email: Direccion de email a verificar.

    Returns:
        "verified"  — MX ok + SMTP acepto el destinatario
        "risky"     — MX ok pero SMTP no confirmo (timeout, catch-all, etc.)
        "invalid"   — Sin MX o SMTP rechazo explicito
    """
    if not email or "@" not in email:
        return "invalid"

    parts = email.strip().lower().split("@")
    if len(parts) != 2 or not parts[0] or not parts[1] or "." not in parts[1]:
        return "invalid"

    domain = parts[1]

    # Paso 1: MX lookup
    mx_host = _get_mx_host(domain)
    if not mx_host:
        logger.info(f"verify_email: sin MX para '{domain}' -> invalid")
        return "invalid"

    logger.debug(f"verify_email: MX={mx_host} para '{domain}'")

    # Paso 2: SMTP probe
    status = _smtp_probe(mx_host, email)
    logger.info(f"verify_email: '{email}' -> {status} (mx={mx_host})")
    return status
