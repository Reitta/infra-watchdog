from contextlib import asynccontextmanager
from datetime import datetime, timezone
from os import getenv
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from .database import Base, engine, get_db
from .models import Incident, Metric, Node
from .schemas import IncidentOut, MetricCreate, MetricOut, NodeStatusOut

API_KEY = getenv("API_KEY", "dev-secret-key")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
DatabaseSession = Annotated[Session, Depends(get_db)]


def require_api_key(api_key: Annotated[str | None, Security(api_key_header)]) -> None:
    if api_key is None or not compare_digest(api_key.encode(), API_KEY.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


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

    node.ip_address = payload.ip_address
    node.os_info = payload.os_info
    node.status = "ONLINE"
    node.last_seen = datetime.now(timezone.utc)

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
    db.commit()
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
