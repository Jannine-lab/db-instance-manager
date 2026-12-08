import pytest
from rest_framework import status

from instances.models import Cluster, DatabaseInstance, Department


@pytest.mark.django_db
def test_department_crud_and_protected_delete(api_client, cluster: Cluster):
    # Create
    create_resp = api_client.post(
        "/api/v1/departments/",
        {"name": "支付业务部", "code": "payment", "owner": "李四", "description": "支付核心团队"},
        format="json",
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    dept_id = create_resp.data["id"]
    assert create_resp.data["instance_count"] == 0

    # Retrieve & List
    get_resp = api_client.get(f"/api/v1/departments/{dept_id}/")
    assert get_resp.status_code == status.HTTP_200_OK
    assert get_resp.data["code"] == "payment"

    list_resp = api_client.get("/api/v1/departments/?search=支付")
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.data["count"] == 1

    # Update
    patch_resp = api_client.patch(
        f"/api/v1/departments/{dept_id}/",
        {"owner": "王五"},
        format="json",
    )
    assert patch_resp.status_code == status.HTTP_200_OK
    assert patch_resp.data["owner"] == "王五"

    # Attach an instance -> DELETE should return 409 Conflict
    inst = DatabaseInstance.objects.create(
        name="pay-mysql-01",
        engine=DatabaseInstance.Engine.MYSQL,
        host="10.1.0.10",
        port=3306,
        department_id=dept_id,
        cluster=cluster,
        username="pay_admin",
        password="PaySecret!2026",
    )
    blocked_delete = api_client.delete(f"/api/v1/departments/{dept_id}/")
    assert blocked_delete.status_code == status.HTTP_409_CONFLICT
    assert blocked_delete.data["code"] == "resource_in_use"

    # Delete instance first -> department DELETE succeeds
    inst.delete()
    ok_delete = api_client.delete(f"/api/v1/departments/{dept_id}/")
    assert ok_delete.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
def test_cluster_crud(api_client):
    create_resp = api_client.post(
        "/api/v1/clusters/",
        {
            "name": "华北测试集群",
            "code": "pg-dev-bj-01",
            "environment": "dev",
            "region": "cn-beijing",
        },
        format="json",
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    cluster_id = create_resp.data["id"]

    filter_resp = api_client.get("/api/v1/clusters/?environment=dev")
    assert filter_resp.status_code == status.HTTP_200_OK
    assert filter_resp.data["count"] == 1

    update_resp = api_client.patch(
        f"/api/v1/clusters/{cluster_id}/",
        {"region": "cn-beijing-b"},
        format="json",
    )
    assert update_resp.status_code == status.HTTP_200_OK
    assert update_resp.data["region"] == "cn-beijing-b"

    del_resp = api_client.delete(f"/api/v1/clusters/{cluster_id}/")
    assert del_resp.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
def test_instance_crud_hides_password_and_preserves_on_partial_update(
    api_client,
    department: Department,
    cluster: Cluster,
):
    # Creating without password must fail validation
    missing_pwd = api_client.post(
        "/api/v1/instances/",
        {
            "name": "no-pwd-db",
            "engine": "mysql",
            "host": "10.2.0.1",
            "port": 3306,
            "department": department.id,
            "cluster": cluster.id,
            "username": "root",
        },
        format="json",
    )
    assert missing_pwd.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in missing_pwd.data

    # Create with password
    create_resp = api_client.post(
        "/api/v1/instances/",
        {
            "name": "user-pg-01",
            "engine": "postgresql",
            "host": "10.2.0.2",
            "port": 5432,
            "role": "primary",
            "status": "active",
            "department": department.id,
            "cluster": cluster.id,
            "username": "pgadmin",
            "password": "SuperSecret#Password",
        },
        format="json",
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    assert "password" not in create_resp.data
    assert create_resp.data["has_password"] is True
    assert create_resp.data["department_name"] == department.name
    assert create_resp.data["cluster_name"] == cluster.name
    instance_id = create_resp.data["id"]

    # List & Filter
    list_resp = api_client.get(f"/api/v1/instances/?engine=postgresql&department={department.id}")
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.data["count"] == 1
    assert "password" not in list_resp.data["results"][0]

    # PATCH without password keeps existing password intact
    patch_resp = api_client.patch(
        f"/api/v1/instances/{instance_id}/",
        {"status": "maintenance"},
        format="json",
    )
    assert patch_resp.status_code == status.HTTP_200_OK
    assert patch_resp.data["status"] == "maintenance"
    assert DatabaseInstance.objects.get(pk=instance_id).password == "SuperSecret#Password"

    # PUT without password preserves password; PUT with password updates it encrypted
    put_keep_resp = api_client.put(
        f"/api/v1/instances/{instance_id}/",
        {
            "name": "user-pg-01",
            "engine": "postgresql",
            "host": "10.2.0.2",
            "port": 5432,
            "role": "replica",
            "status": "active",
            "department": department.id,
            "cluster": cluster.id,
            "username": "pgadmin",
        },
        format="json",
    )
    assert put_keep_resp.status_code == status.HTTP_200_OK
    assert put_keep_resp.data["role"] == "replica"
    assert DatabaseInstance.objects.get(pk=instance_id).password == "SuperSecret#Password"

    # Delete
    del_resp = api_client.delete(f"/api/v1/instances/{instance_id}/")
    assert del_resp.status_code == status.HTTP_204_NO_CONTENT
    assert not DatabaseInstance.objects.filter(pk=instance_id).exists()


@pytest.mark.django_db
def test_instance_list_avoids_n_plus_one_queries(
    api_client,
    django_assert_num_queries,
    department: Department,
    cluster: Cluster,
):
    for idx in range(5):
        DatabaseInstance.objects.create(
            name=f"perf-mysql-{idx}",
            engine=DatabaseInstance.Engine.MYSQL,
            host=f"10.20.0.{idx + 1}",
            port=3306,
            department=department,
            cluster=cluster,
            username="admin",
            password=f"Pwd#{idx}Secret123",
        )

    # 1 COUNT(*) for pagination + 1 JOINed SELECT via select_related("department", "cluster")
    with django_assert_num_queries(2):
        resp = api_client.get("/api/v1/instances/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 5


@pytest.mark.django_db
def test_health_and_openapi_endpoints(api_client):
    assert api_client.get("/health/").status_code == status.HTTP_200_OK
    assert api_client.get("/api/schema/").status_code == status.HTTP_200_OK
    assert api_client.get("/api/docs/").status_code == status.HTTP_200_OK
