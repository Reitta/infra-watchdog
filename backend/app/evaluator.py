from datetime import datetime, timedelta, timezone
from os import getenv

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .models import Incident, Metric, Node

CPU_THRESHOLD = float(getenv("CPU_THRESHOLD", "85.0"))
RAM_THRESHOLD = float(getenv("RAM_THRESHOLD", "85.0"))
DISK_THRESHOLD = float(getenv("DISK_THRESHOLD", "90.0"))
LATENCY_THRESHOLD = float(getenv("LATENCY_THRESHOLD", "150.0"))
ALERT_COOLDOWN_MINUTES = float(getenv("ALERT_COOLDOWN_MINUTES", "15"))
NODE_OFFLINE = "NODE_OFFLINE"


def open_incident(
    db: Session, node_id: int, metric_type: str, message: str, now: datetime
) -> str | None:
    cutoff = now - timedelta(minutes=ALERT_COOLDOWN_MINUTES)
    recent_incident = select(Incident.id).where(
        Incident.node_id == node_id,
        Incident.metric_type == metric_type,
        Incident.resolved.is_(False),
        Incident.created_at >= cutoff,
    )
    if db.scalar(recent_incident.limit(1)) is not None:
        return None

    db.add(
        Incident(
            node_id=node_id,
            severity="CRITICAL",
            metric_type=metric_type,
            message=message,
            created_at=now,
        )
    )
    return f"[CRITICAL] {message}"


def resolve_incidents(
    db: Session, node: Node, metric_type: str, now: datetime
) -> str | None:
    result = db.execute(
        update(Incident)
        .where(
            Incident.node_id == node.id,
            Incident.metric_type == metric_type,
            Incident.resolved.is_(False),
        )
        .values(resolved=True, resolved_at=now)
    )
    if result.rowcount > 0:
        return f"[RECUPERACIÓN] {node.hostname} · {metric_type}"
    return None


def evaluate_metric(db: Session, node: Node, metric: Metric) -> list[str]:
    now = datetime.now(timezone.utc)
    rules = [
        ("CPU", metric.cpu_percent, CPU_THRESHOLD, "%"),
        ("RAM", metric.ram_percent, RAM_THRESHOLD, "%"),
        ("DISK", metric.disk_percent, DISK_THRESHOLD, "%"),
        ("LATENCY", metric.latency_ms, LATENCY_THRESHOLD, " ms"),
    ]
    checks = [
        (metric_type, value >= threshold, f"{value:g}{unit} (umbral {threshold:g}{unit})")
        for metric_type, value, threshold, unit in rules
    ]
    checks.extend(
        (f"SERVICE:{name}", not running, "servicio caído")
        for name, running in metric.services_status.items()
    )
    checks.append((NODE_OFFLINE, False, ""))

    alerts = []
    for metric_type, triggered, detail in checks:
        if triggered:
            message = f"{node.hostname} · {metric_type} · {detail}"
            alert = open_incident(db, node.id, metric_type, message, now)
        else:
            alert = resolve_incidents(db, node, metric_type, now)
        if alert is not None:
            alerts.append(alert)
    return alerts
