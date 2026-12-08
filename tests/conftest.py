import pytest
from cryptography.fernet import Fernet
from rest_framework.test import APIClient

from instances.models import Cluster, DatabaseInstance, Department


@pytest.fixture(autouse=True)
def _test_settings(settings):
    settings.FIELD_ENCRYPTION_KEYS = [Fernet.generate_key().decode("ascii")]
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_TASK_EAGER_PROPAGATES = True


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def department(db) -> Department:
    return Department.objects.create(
        name="基础架构部",
        code="infra",
        owner="张三",
        description="负责核心数据库与中间件平台",
    )


@pytest.fixture
def cluster(db) -> Cluster:
    return Cluster.objects.create(
        name="华东生产主集群",
        code="mysql-prod-hz-01",
        environment=Cluster.Environment.PROD,
        region="cn-hangzhou",
        description="华东可用区 A 核心生产集群",
    )


@pytest.fixture
def database_instance(department: Department, cluster: Cluster) -> DatabaseInstance:
    return DatabaseInstance.objects.create(
        name="order-mysql-primary",
        engine=DatabaseInstance.Engine.MYSQL,
        host="127.0.0.1",
        port=3306,
        role=DatabaseInstance.Role.PRIMARY,
        status=DatabaseInstance.Status.ACTIVE,
        department=department,
        cluster=cluster,
        username="db_admin",
        password="Initial#SecretPassword123",
    )
