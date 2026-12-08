import socket
from unittest.mock import patch

import pytest
from rest_framework import status

from instances.models import Cluster, DatabaseInstance, Department


@pytest.mark.django_db
def test_tcp_probe_reachable_against_local_listener(api_client, department: Department, cluster: Cluster):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        bound_port = server.getsockname()[1]

        instance = DatabaseInstance.objects.create(
            name="reachable-local-db",
            engine=DatabaseInstance.Engine.MYSQL,
            host="127.0.0.1",
            port=bound_port,
            department=department,
            cluster=cluster,
            username="probe_user",
            password="ProbePassword!123",
        )

        resp = api_client.post(f"/api/v1/instances/{instance.id}/probe/", {"timeout": 2.0}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["instance_id"] == instance.id
    assert resp.data["reachable"] is True
    assert resp.data["error"] == ""
    assert resp.data["latency_ms"] >= 0

    instance.refresh_from_db()
    assert instance.last_probe_reachable is True
    assert instance.last_probe_latency_ms is not None
    assert instance.last_probed_at is not None


@pytest.mark.django_db
def test_tcp_probe_connection_refused(api_client, database_instance: DatabaseInstance):
    with patch("instances.services.probe.socket.create_connection", side_effect=ConnectionRefusedError):
        resp = api_client.post(f"/api/v1/instances/{database_instance.id}/probe/", {}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["reachable"] is False
    assert resp.data["error"] == "Connection refused"

    database_instance.refresh_from_db()
    assert database_instance.last_probe_reachable is False
    assert database_instance.last_probed_at is not None


@pytest.mark.django_db
def test_tcp_probe_timeout(api_client, database_instance: DatabaseInstance):
    with patch("instances.services.probe.socket.create_connection", side_effect=TimeoutError):
        resp = api_client.post(
            f"/api/v1/instances/{database_instance.id}/probe/",
            {"timeout": 1.5},
            format="json",
        )

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["reachable"] is False
    assert "timed out" in resp.data["error"].lower()


@pytest.mark.django_db
def test_tcp_probe_rejects_invalid_timeout(api_client, database_instance: DatabaseInstance):
    resp = api_client.post(
        f"/api/v1/instances/{database_instance.id}/probe/",
        {"timeout": 99.0},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "timeout" in resp.data
