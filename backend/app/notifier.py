import logging
from os import getenv

import httpx

logger = logging.getLogger(__name__)


def send_telegram_alert(message: str) -> None:
    token = getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print(f"[ALERTA SIMULADA] {message}", flush=True)
        return

    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=5.0,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("No se pudo enviar la alerta a Telegram (%s).", type(error).__name__)
