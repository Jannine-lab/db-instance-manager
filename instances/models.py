from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.fields import EncryptedTextField
from core.models import TimestampedModel


class Department(TimestampedModel):
    """Enterprise department owning database instances."""

    name = models.CharField("部门名称", max_length=100, unique=True)
    code = models.CharField("部门编码", max_length=50, unique=True)
    owner = models.CharField("负责人", max_length=100, blank=True, default="")
    description = models.TextField("描述", blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name = "部门"
        verbose_name_plural = "部门"

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class Cluster(TimestampedModel):
    """Logical or physical database cluster hosting instances."""

    class Environment(models.TextChoices):
        DEV = "dev", "开发环境"
        STAGING = "staging", "预发环境"
        PROD = "prod", "生产环境"

    name = models.CharField("集群名称", max_length=100, unique=True)
    code = models.CharField("集群编码", max_length=50, unique=True)
    environment = models.CharField(
        "环境",
        max_length=20,
        choices=Environment.choices,
        default=Environment.PROD,
    )
    region = models.CharField("地域/机房", max_length=64, blank=True, default="")
    description = models.TextField("描述", blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name = "集群"
        verbose_name_plural = "集群"

    def __str__(self) -> str:
        return f"{self.name} [{self.environment}]"


class DatabaseInstance(TimestampedModel):
    """Managed internal database instance with encrypted credentials and probe snapshot."""

    class Engine(models.TextChoices):
        MYSQL = "mysql", "MySQL"
        POSTGRESQL = "postgresql", "PostgreSQL"
        REDIS = "redis", "Redis"
        MONGODB = "mongodb", "MongoDB"
        ORACLE = "oracle", "Oracle"
        OTHER = "other", "Other"

    class Role(models.TextChoices):
        PRIMARY = "primary", "主库"
        REPLICA = "replica", "从库"
        STANDALONE = "standalone", "单节点"

    class Status(models.TextChoices):
        ACTIVE = "active", "运行中"
        MAINTENANCE = "maintenance", "维护中"
        OFFLINE = "offline", "已下线"

    name = models.CharField("实例名称", max_length=128, unique=True)
    engine = models.CharField(
        "数据库引擎",
        max_length=32,
        choices=Engine.choices,
        default=Engine.MYSQL,
    )
    host = models.CharField("主机地址", max_length=255)
    port = models.PositiveIntegerField(
        "端口",
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
    )
    role = models.CharField(
        "节点角色",
        max_length=20,
        choices=Role.choices,
        default=Role.STANDALONE,
    )
    status = models.CharField(
        "运行状态",
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="instances",
        verbose_name="所属部门",
    )
    cluster = models.ForeignKey(
        Cluster,
        on_delete=models.PROTECT,
        related_name="instances",
        verbose_name="所属集群",
    )
    username = models.CharField("账号", max_length=128)
    password = EncryptedTextField("密码(加密存储)")
    password_rotated_at = models.DateTimeField("最近密码轮换时间", null=True, blank=True)
    last_probe_reachable = models.BooleanField("最近探测是否可达", null=True, blank=True)
    last_probe_latency_ms = models.FloatField("最近探测耗时(ms)", null=True, blank=True)
    last_probed_at = models.DateTimeField("最近探测时间", null=True, blank=True)
    description = models.TextField("备注", blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name = "数据库实例"
        verbose_name_plural = "数据库实例"
        constraints = [
            models.UniqueConstraint(
                fields=["host", "port"],
                name="uniq_instance_host_port",
            ),
        ]
        indexes = [
            models.Index(
                fields=["department", "cluster"],
                name="idx_instance_dept_cluster",
            ),
            models.Index(
                fields=["status"],
                name="idx_instance_status",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.host}:{self.port})"


class PasswordRotationLog(models.Model):
    """Audit log recording each password rotation with an encrypted credential snapshot."""

    class TriggerSource(models.TextChoices):
        SCHEDULED = "scheduled", "定时轮换"
        MANUAL = "manual", "手动轮换"

    class Status(models.TextChoices):
        SUCCESS = "success", "成功"
        FAILED = "failed", "失败"

    instance = models.ForeignKey(
        DatabaseInstance,
        on_delete=models.CASCADE,
        related_name="rotation_logs",
        verbose_name="数据库实例",
    )
    username = models.CharField("轮换账号", max_length=128)
    encrypted_password = EncryptedTextField("加密密码快照", blank=True, default="")
    trigger_source = models.CharField(
        "触发方式",
        max_length=20,
        choices=TriggerSource.choices,
        default=TriggerSource.SCHEDULED,
    )
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.SUCCESS,
    )
    error_message = models.TextField("错误信息", blank=True, default="")
    rotated_at = models.DateTimeField("轮换时间", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-rotated_at", "-id"]
        verbose_name = "密码轮换记录"
        verbose_name_plural = "密码轮换记录"

    def __str__(self) -> str:
        return f"{self.instance.name} @ {self.rotated_at:%Y-%m-%d %H:%M:%S} [{self.status}]"


class DailyInstanceStat(TimestampedModel):
    """Daily aggregated database instance counts by department and cluster."""

    stat_date = models.DateField("统计日期", db_index=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        related_name="daily_stats",
        verbose_name="部门",
    )
    cluster = models.ForeignKey(
        Cluster,
        on_delete=models.CASCADE,
        related_name="daily_stats",
        verbose_name="集群",
    )
    instance_count = models.PositiveIntegerField("实例总数")
    active_count = models.PositiveIntegerField("运行中实例数", default=0)

    class Meta:
        ordering = ["-stat_date", "department_id", "cluster_id"]
        verbose_name = "每日实例统计"
        verbose_name_plural = "每日实例统计"
        constraints = [
            models.UniqueConstraint(
                fields=["stat_date", "department", "cluster"],
                name="uniq_daily_stat_date_dept_cluster",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.stat_date} | {self.department.name} / {self.cluster.name}: {self.instance_count}"
