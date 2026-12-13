import logging
import platform
import subprocess

import psutil

logger = logging.getLogger(__name__)
COMMAND_TIMEOUT_SECONDS = 5


def _run_command(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        command, capture_output=True, timeout=COMMAND_TIMEOUT_SECONDS, check=False
    )


def _try_heal(name: str, command: list[str]) -> None:
    try:
        result = _run_command(command)
        if result.returncode != 0:
            logger.warning("No se pudo iniciar %s (código %s).", name, result.returncode)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("No se pudo iniciar %s: %s", name, exc)


def check_and_heal_services(services: list[str], auto_heal: bool) -> dict[str, bool]:
    system = platform.system()
    statuses = dict.fromkeys(services, False)
    for name in statuses:
        try:
            if system == "Windows":
                service = psutil.win_service_get(name)
                status = service.status()
                if status == "stopped" and auto_heal:
                    _try_heal(name, ["net", "start", name])
                    status = service.status()
                statuses[name] = status == "running"
            elif system == "Linux":
                query = ["systemctl", "is-active", "--", name]
                status = _run_command(query)
                if status.stdout.strip() in {b"inactive", b"failed"} and auto_heal:
                    _try_heal(name, ["systemctl", "restart", "--", name])
                    status = _run_command(query)
                statuses[name] = status.returncode == 0
        except (OSError, psutil.Error, subprocess.SubprocessError) as exc:
            logger.warning("No se pudo consultar %s: %s", name, exc)
    return statuses
