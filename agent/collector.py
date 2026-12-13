import logging
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import time

import httpx
import psutil
import yaml

if __package__:
    from .remediator import check_and_heal_services
else:
    from remediator import check_and_heal_services

logger = logging.getLogger(__name__)
CONFIG_PATH = Path(__file__).with_name("config.yaml")
PING_TIME = re.compile(rb"(?:=|<)\s*(\d+(?:[.,]\d+)?)\s*ms\b", re.IGNORECASE)


def load_config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as file:
        config = yaml.safe_load(file)
    config["server_url"] = os.getenv("SERVER_URL", config["server_url"])
    config["api_key"] = os.getenv("API_KEY", config["api_key"])
    if isinstance(config["watched_services"], dict):
        config["watched_services"] = config["watched_services"].get(platform.system(), [])
    return config


def local_ip_address() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 53))
            return probe.getsockname()[0]
    except OSError:
        for addresses in psutil.net_if_addrs().values():
            for address in addresses:
                if address.family == socket.AF_INET and not address.address.startswith("127."):
                    return address.address
        return "127.0.0.1"


def ping_latency(host: str) -> float:
    if not host or host.startswith("-") or any(char.isspace() for char in host):
        return -1.0
    if platform.system() == "Windows":
        command = ["ping", "-n", "1", "-w", "2000", host]
    else:
        command = ["ping", "-c", "1", host]
    try:
        result = subprocess.run(command, capture_output=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return -1.0
    match = PING_TIME.search(result.stdout) if result.returncode == 0 else None
    return float(match[1].replace(b",", b".")) if match else -1.0


def collect_metrics(config: dict) -> dict:
    root = "C:\\" if platform.system() == "Windows" else "/"
    return {
        "hostname": socket.gethostname(),
        "ip_address": local_ip_address(),
        "os_info": platform.platform(),
        "cpu_percent": psutil.cpu_percent(interval=1),
        "ram_percent": psutil.virtual_memory().percent,
        "disk_percent": psutil.disk_usage(root).percent,
        "latency_ms": ping_latency(config["ping_host"]),
        "services_status": check_and_heal_services(
            config["watched_services"], config["auto_heal"]
        ),
    }


def main() -> None:
    config = load_config()
    with httpx.Client(headers={"X-API-Key": config["api_key"]}, timeout=5) as client:
        while True:
            started = time.monotonic()
            metrics = collect_metrics(config)
            try:
                response = client.post(config["server_url"], json=metrics)
                response.raise_for_status()
                logger.info("Métricas de %s enviadas (HTTP %s).", metrics["hostname"], response.status_code)
            except httpx.HTTPStatusError as exc:
                logger.warning("El servidor rechazó las métricas (HTTP %s).", exc.response.status_code)
            except httpx.RequestError as exc:
                logger.warning("No se pudieron enviar las métricas: %s", exc)
            time.sleep(max(0, config["interval_seconds"] - (time.monotonic() - started)))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        main()
    except KeyboardInterrupt:
        pass
