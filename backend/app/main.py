import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from os import getenv
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from .database import Base, SessionLocal, engine, get_db
from .evaluator import NODE_OFFLINE, evaluate_metric, open_incident
from .models import Incident, Metric, Node
from .notifier import send_telegram_alert
from .schemas import IncidentOut, MetricCreate, MetricOut, NodeStatusOut

API_KEY = getenv("API_KEY", "dev-secret-key")
HEARTBEAT_INTERVAL_SECONDS = 30
HEARTBEAT_TIMEOUT_SECONDS = 45
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
DatabaseSession = Annotated[Session, Depends(get_db)]
logger = logging.getLogger(__name__)


def require_api_key(api_key: Annotated[str | None, Security(api_key_header)]) -> None:
    if api_key is None or not compare_digest(api_key.encode(), API_KEY.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


def check_heartbeats() -> None:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=HEARTBEAT_TIMEOUT_SECONDS)
    stale = (Node.status == "ONLINE", Node.last_seen < cutoff)
    alerts = []
    with SessionLocal.begin() as db:
        candidates = select(Node.id, Node.hostname).where(*stale).order_by(Node.id)
        nodes = db.execute(candidates).all()
        for node_id, hostname in nodes:
            # Recheck the deadline in case a metric arrived after the SELECT.
            result = db.execute(
                update(Node).where(Node.id == node_id, *stale).values(status="OFFLINE")
            )
            if result.rowcount != 1:
                continue
            message = f"{hostname} · {NODE_OFFLINE} · sin métricas en {HEARTBEAT_TIMEOUT_SECONDS} s"
            alert = open_incident(db, node_id, NODE_OFFLINE, message, now)
            if alert is not None:
                alerts.append(alert)

    for alert in alerts:
        send_telegram_alert(alert)


async def monitor_heartbeats(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=HEARTBEAT_INTERVAL_SECONDS)
        except TimeoutError:
            try:
                await asyncio.to_thread(check_heartbeats)
            except Exception:
                logger.exception("Error al comprobar el heartbeat de los nodos.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    stop = asyncio.Event()
    heartbeat_task = asyncio.create_task(monitor_heartbeats(stop))
    try:
        yield
    finally:
        stop.set()
        await heartbeat_task


app = FastAPI(title="Infra Watchdog", lifespan=lifespan)


@app.post(
    "/api/v1/metrics",
    status_code=status.HTTP_201_CREATED,
    response_model=MetricOut,
    dependencies=[Depends(require_api_key)],
)
def create_metric(payload: MetricCreate, db: DatabaseSession) -> MetricOut:
    node_query = select(Node).where(Node.hostname == payload.hostname)
    node = db.scalar(node_query)
    if node is None:
        node = Node(hostname=payload.hostname, ip_address=payload.ip_address, os_info=payload.os_info)
        db.add(node)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            # Another request may have inserted this hostname first.
            node = db.scalar(node_query)
            if node is None:
                raise

    # Always write the status in case the heartbeat changed it after the SELECT.
    db.execute(
        update(Node)
        .where(Node.id == node.id)
        .values(
            ip_address=payload.ip_address,
            os_info=payload.os_info,
            status="ONLINE",
            last_seen=datetime.now(timezone.utc),
        )
    )

    metric = Metric(
        node_id=node.id,
        cpu_percent=payload.cpu_percent,
        ram_percent=payload.ram_percent,
        disk_percent=payload.disk_percent,
        latency_ms=payload.latency_ms,
        services_status=payload.services_status,
    )
    db.add(metric)
    db.flush()
    result = MetricOut.model_validate(metric)
    alerts = evaluate_metric(db, node, metric)
    db.commit()
    for alert in alerts:
        send_telegram_alert(alert)
    return result


@app.get("/api/v1/nodes", response_model=list[NodeStatusOut])
def list_nodes(db: DatabaseSession) -> list[NodeStatusOut]:
    candidate = aliased(Metric)
    latest_metric_id = (
        select(candidate.id)
        .where(candidate.node_id == Node.id)
        .order_by(candidate.created_at.desc(), candidate.id.desc())
        .limit(1)
        .correlate(Node)
        .scalar_subquery()
    )
    query = (
        select(Node, Metric)
        .outerjoin(Metric, Metric.id == latest_metric_id)
        .order_by(Node.id)
    )
    return [
        NodeStatusOut.model_validate(node).model_copy(
            update={"latest_metric": MetricOut.model_validate(metric) if metric else None}
        )
        for node, metric in db.execute(query)
    ]


@app.get("/api/v1/incidents", response_model=list[IncidentOut])
def list_incidents(db: DatabaseSession) -> list[IncidentOut]:
    query = (
        select(Incident, Node.hostname)
        .outerjoin(Node, Node.id == Incident.node_id)
        .order_by(Incident.created_at.desc(), Incident.id.desc())
        .limit(50)
    )
    return [
        IncidentOut.model_validate(incident).model_copy(update={"hostname": hostname})
        for incident, hostname in db.execute(query)
    ]


app.mount("/", StaticFiles(directory="static", html=True), name="static")
