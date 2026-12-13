from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict


class MetricCreate(BaseModel):
    hostname: str
    ip_address: str
    os_info: str
    cpu_percent: float
    ram_percent: float
    disk_percent: float
    latency_ms: float
    services_status: dict[str, bool]


class MetricOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    node_id: int
    cpu_percent: float
    ram_percent: float
    disk_percent: float
    latency_ms: float
    services_status: dict[str, bool]
    created_at: datetime


class NodeStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    hostname: str
    ip_address: str
    os_info: str
    status: str
    last_seen: datetime
    latest_metric: Optional[MetricOut] = None


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    node_id: int
    severity: Literal["WARNING", "CRITICAL"]
    metric_type: str
    message: str
    resolved: bool
    auto_healed: bool
    created_at: datetime
    resolved_at: Optional[datetime]
    hostname: Optional[str] = None
