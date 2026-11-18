import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.main import create_app
from app.worker import record_heartbeat


def test_health_reports_database_and_postgis(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["postgis_version"].startswith("3.")


def test_worker_not_alive_before_first_heartbeat(client: TestClient) -> None:
    worker = client.get("/api/health").json()["worker"]

    assert worker == {"alive": False, "last_seen": None, "seconds_ago": None}


def test_worker_alive_after_heartbeat(client: TestClient, db: Engine) -> None:
    record_heartbeat(db, "test-worker")

    worker = client.get("/api/health").json()["worker"]

    assert worker["alive"] is True
    assert worker["seconds_ago"] < 5


def test_stale_heartbeat_means_worker_down(client: TestClient, db: Engine) -> None:
    with db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO worker_heartbeat (worker_name, seen_at) "
                "VALUES ('old-worker', now() - interval '1 hour')"
            )
        )

    worker = client.get("/api/health").json()["worker"]

    assert worker["alive"] is False
    assert worker["seconds_ago"] >= 3600


@pytest.mark.parametrize(
    ("host", "port"),
    [
        pytest.param("127.0.0.1", 1, id="connection-refused"),
        # TEST-NET-1 (RFC 5737) is never assigned: the connection attempt just gets no answer.
        pytest.param("192.0.2.1", 5432, id="no-answer"),
    ],
)
def test_health_answers_503_quickly_when_database_is_unreachable(
    settings: Settings, host: str, port: int
) -> None:
    unreachable = settings.model_copy(
        update={"postgres_host": host, "postgres_port": port, "db_connect_timeout_seconds": 2}
    )
    started = time.monotonic()

    with TestClient(create_app(unreachable)) as client:
        response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"
    # A health check must answer precisely when the database can't.
    assert time.monotonic() - started < 10
