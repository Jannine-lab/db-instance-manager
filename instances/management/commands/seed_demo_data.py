from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from instances.models import (
    Cluster,
    DailyInstanceStat,
    DatabaseInstance,
    Department,
    PasswordRotationLog,
)
from instances.services import collect_daily_stats, probe_instance, rotate_instance_password


class Command(BaseCommand):
    help = "Idempotently seed realistic demo departments, clusters, instances, rotation logs, and daily stats."

    def add_arguments(self, parser):
        parser.add_argument(
            "--local-port",
            type=int,
            default=8001,
            help="Local TCP port used for a reachable demo instance (default: 8001).",
        )

    def handle(self, *args, **options):
        local_port = options["local_port"]

        departments_spec = [
            ("基础架构部", "infra", "张明", "负责核心数据库平台、存储与中间件运维"),
            ("支付业务部", "payment", "李雯", "负责清算、账务与支付网关核心交易库"),
            ("风控数据部", "risk", "陈浩", "负责实时反欺诈与风控特征存储"),
        ]
        depts = {}
        for name, code, owner, desc in departments_spec:
            dept, _ = Department.objects.get_or_create(
                code=code,
                defaults={"name": name, "owner": owner, "description": desc},
            )
            depts[code] = dept

        clusters_spec = [
            ("华东生产主集群", "hz-prod-01", Cluster.Environment.PROD, "cn-hangzhou", "华东可用区 A 核心生产数据库集群"),
            ("华北容灾集群", "bj-prod-02", Cluster.Environment.PROD, "cn-beijing", "华北异地容灾与只读分流集群"),
            ("预发联调集群", "hz-staging-01", Cluster.Environment.STAGING, "cn-hangzhou", "灰度与预发验证集群"),
            ("研发测试集群", "sh-dev-01", Cluster.Environment.DEV, "cn-shanghai", "日常开发自测共享集群"),
        ]
        clusters = {}
        for name, code, env, region, desc in clusters_spec:
            cluster, _ = Cluster.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "environment": env,
                    "region": region,
                    "description": desc,
                },
            )
            clusters[code] = cluster

        instances_spec = [
            {
                "name": "local-demo-mysql-primary",
                "engine": DatabaseInstance.Engine.MYSQL,
                "host": "127.0.0.1",
                "port": local_port,
                "role": DatabaseInstance.Role.PRIMARY,
                "status": DatabaseInstance.Status.ACTIVE,
                "department": depts["infra"],
                "cluster": clusters["hz-prod-01"],
                "username": "infra_admin",
                "password": "DemoInit#Infra2026!",
                "description": f"指向本机 {local_port} 端口的可达演示实例，点击 TCP 探测可直接验证连通性",
            },
            {
                "name": "pay-ledger-mysql-primary",
                "engine": DatabaseInstance.Engine.MYSQL,
                "host": "10.20.1.11",
                "port": 3306,
                "role": DatabaseInstance.Role.PRIMARY,
                "status": DatabaseInstance.Status.ACTIVE,
                "department": depts["payment"],
                "cluster": clusters["hz-prod-01"],
                "username": "pay_rw",
                "password": "DemoInit#PayLedger01",
                "description": "支付总账核心主库",
            },
            {
                "name": "pay-ledger-mysql-replica",
                "engine": DatabaseInstance.Engine.MYSQL,
                "host": "10.20.2.12",
                "port": 3306,
                "role": DatabaseInstance.Role.REPLICA,
                "status": DatabaseInstance.Status.ACTIVE,
                "department": depts["payment"],
                "cluster": clusters["bj-prod-02"],
                "username": "pay_ro",
                "password": "DemoInit#PayReplica02",
                "description": "支付总账异地只读从库",
            },
            {
                "name": "risk-feature-pg-primary",
                "engine": DatabaseInstance.Engine.POSTGRESQL,
                "host": "10.30.1.21",
                "port": 5432,
                "role": DatabaseInstance.Role.PRIMARY,
                "status": DatabaseInstance.Status.ACTIVE,
                "department": depts["risk"],
                "cluster": clusters["hz-prod-01"],
                "username": "risk_dba",
                "password": "DemoInit#RiskPg2026",
                "description": "实时风控规则与画像 PostgreSQL 主库",
            },
            {
                "name": "risk-cache-redis-01",
                "engine": DatabaseInstance.Engine.REDIS,
                "host": "10.30.2.31",
                "port": 6379,
                "role": DatabaseInstance.Role.STANDALONE,
                "status": DatabaseInstance.Status.ACTIVE,
                "department": depts["risk"],
                "cluster": clusters["bj-prod-02"],
                "username": "default",
                "password": "DemoInit#RedisRisk01",
                "description": "黑名单与限流实时缓存",
            },
            {
                "name": "infra-audit-mongo-staging",
                "engine": DatabaseInstance.Engine.MONGODB,
                "host": "127.0.0.1",
                "port": 27099,
                "role": DatabaseInstance.Role.STANDALONE,
                "status": DatabaseInstance.Status.MAINTENANCE,
                "department": depts["infra"],
                "cluster": clusters["hz-staging-01"],
                "username": "audit_svc",
                "password": "DemoInit#MongoAudit",
                "description": "本机未监听端口示例，点击 TCP 探测可直观体验连接被拒反馈",
            },
            {
                "name": "pay-sandbox-pg-dev",
                "engine": DatabaseInstance.Engine.POSTGRESQL,
                "host": "10.99.0.15",
                "port": 5432,
                "role": DatabaseInstance.Role.STANDALONE,
                "status": DatabaseInstance.Status.ACTIVE,
                "department": depts["payment"],
                "cluster": clusters["sh-dev-01"],
                "username": "dev_user",
                "password": "DemoInit#PayDev01",
                "description": "支付研发沙箱联调库",
            },
            {
                "name": "infra-legacy-oracle-offline",
                "engine": DatabaseInstance.Engine.ORACLE,
                "host": "10.99.8.88",
                "port": 1521,
                "role": DatabaseInstance.Role.STANDALONE,
                "status": DatabaseInstance.Status.OFFLINE,
                "department": depts["infra"],
                "cluster": clusters["sh-dev-01"],
                "username": "legacy_ro",
                "password": "DemoInit#OracleOld",
                "description": "已归档下线的历史兼容库",
            },
        ]

        created_instances = []
        for spec in instances_spec:
            inst, created = DatabaseInstance.objects.get_or_create(
                name=spec["name"],
                defaults=spec,
            )
            if created:
                created_instances.append(inst)

        # Generate initial encrypted rotation logs for newly created demo instances
        for inst in created_instances:
            rotate_instance_password(inst, trigger_source=PasswordRotationLog.TriggerSource.SCHEDULED)

        # Probe the two localhost demo instances to populate realistic initial reachability snapshots
        for local_name in ("local-demo-mysql-primary", "infra-audit-mongo-staging"):
            inst = DatabaseInstance.objects.filter(name=local_name).first()
            if inst and inst.last_probed_at is None:
                probe_instance(inst, timeout=0.5, persist=True)

        # Populate today's and past 2 days' daily stats so date-switching in charts works immediately
        today = timezone.localdate()
        collect_daily_stats(stat_date=today)

        yesterday = today - timedelta(days=1)
        if not DailyInstanceStat.objects.filter(stat_date=yesterday).exists():
            collect_daily_stats(stat_date=yesterday)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded demo data: {Department.objects.count()} departments, "
                f"{Cluster.objects.count()} clusters, {DatabaseInstance.objects.count()} instances, "
                f"{DailyInstanceStat.objects.count()} daily stat rows."
            )
        )
