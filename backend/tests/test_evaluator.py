import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.app import evaluator
from backend.app.database import Base
from backend.app.models import Incident, Metric, Node


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setattr(evaluator, "CPU_THRESHOLD", 85.0)
    monkeypatch.setattr(evaluator, "RAM_THRESHOLD", 85.0)
    monkeypatch.setattr(evaluator, "DISK_THRESHOLD", 90.0)
    monkeypatch.setattr(evaluator, "LATENCY_THRESHOLD", 150.0)
    monkeypatch.setattr(evaluator, "ALERT_COOLDOWN_MINUTES", 15)
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


@pytest.fixture
def node(session):
    node = Node(hostname="test-node", ip_address="127.0.0.1", os_info="Linux")
    session.add(node)
    session.flush()
    return node


def evaluate(session, node, cpu_percent=30.0, services_status=None):
    metric = Metric(
        node_id=node.id,
        cpu_percent=cpu_percent,
        ram_percent=40.0,
        disk_percent=50.0,
        latency_ms=20.0,
        services_status=services_status or {},
    )
    session.add(metric)
    alerts = evaluator.evaluate_metric(session, node, metric)
    session.commit()
    return alerts


def test_high_cpu_opens_incident(session, node):
    alerts = evaluate(session, node, cpu_percent=92.0)

    incident = session.scalars(select(Incident)).one()
    assert incident.node_id == node.id
    assert incident.metric_type == "CPU"
    assert incident.severity == "CRITICAL"
    assert incident.resolved is False
    assert incident.resolved_at is None
    assert len(alerts) == 1


def test_cooldown_suppresses_duplicate_incident(session, node):
    first_alerts = evaluate(session, node, cpu_percent=92.0)
    incident_id = session.scalars(select(Incident.id)).one()
    second_alerts = evaluate(session, node, cpu_percent=95.0)

    incident = session.scalars(select(Incident)).one()
    assert incident.id == incident_id
    assert incident.resolved is False
    assert len(first_alerts) == 1
    assert second_alerts == []


def test_normal_cpu_resolves_open_incident(session, node):
    evaluate(session, node, cpu_percent=92.0)
    incident_id = session.scalars(select(Incident.id)).one()
    alerts = evaluate(session, node, cpu_percent=30.0)

    incident = session.scalars(select(Incident)).one()
    assert incident.id == incident_id
    assert incident.resolved is True
    assert incident.resolved_at is not None
    assert len(alerts) == 1


def test_stopped_service_opens_critical_incident(session, node):
    alerts = evaluate(session, node, services_status={"ssh": False, "cron": True})

    incident = session.scalars(select(Incident)).one()
    assert incident.node_id == node.id
    assert incident.metric_type == "SERVICE:ssh"
    assert incident.severity == "CRITICAL"
    assert incident.resolved is False
    assert len(alerts) == 1
