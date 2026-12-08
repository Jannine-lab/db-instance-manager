from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import (
    Cluster,
    DailyInstanceStat,
    DatabaseInstance,
    Department,
    PasswordRotationLog,
)


class DepartmentSerializer(serializers.ModelSerializer):
    instance_count = serializers.SerializerMethodField()

    class Meta:
        model = Department
        fields = [
            "id",
            "name",
            "code",
            "owner",
            "description",
            "instance_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "instance_count", "created_at", "updated_at"]

    @extend_schema_field(int)
    def get_instance_count(self, obj: Department) -> int:
        annotated = getattr(obj, "annotated_instance_count", None)
        if annotated is not None:
            return annotated
        return obj.instances.count()


class ClusterSerializer(serializers.ModelSerializer):
    instance_count = serializers.SerializerMethodField()

    class Meta:
        model = Cluster
        fields = [
            "id",
            "name",
            "code",
            "environment",
            "region",
            "description",
            "instance_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "instance_count", "created_at", "updated_at"]

    @extend_schema_field(int)
    def get_instance_count(self, obj: Cluster) -> int:
        annotated = getattr(obj, "annotated_instance_count", None)
        if annotated is not None:
            return annotated
        return obj.instances.count()


class DatabaseInstanceSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    cluster_name = serializers.CharField(source="cluster.name", read_only=True)
    password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
        trim_whitespace=False,
        style={"input_type": "password"},
        help_text="数据库密码（仅写入，数据库加密存储，接口响应不回显明文）",
    )
    has_password = serializers.SerializerMethodField()

    class Meta:
        model = DatabaseInstance
        fields = [
            "id",
            "name",
            "engine",
            "host",
            "port",
            "role",
            "status",
            "department",
            "department_name",
            "cluster",
            "cluster_name",
            "username",
            "password",
            "has_password",
            "password_rotated_at",
            "last_probe_reachable",
            "last_probe_latency_ms",
            "last_probed_at",
            "description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "department_name",
            "cluster_name",
            "has_password",
            "password_rotated_at",
            "last_probe_reachable",
            "last_probe_latency_ms",
            "last_probed_at",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(bool)
    def get_has_password(self, obj: DatabaseInstance) -> bool:
        return bool(obj.password)

    def validate_host(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise serializers.ValidationError("主机地址不能为空且不能包含空白字符。")
        return cleaned

    def validate(self, attrs: dict) -> dict:
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "创建数据库实例时必须提供密码。"})
        return attrs


class TcpProbeRequestSerializer(serializers.Serializer):
    timeout = serializers.FloatField(
        required=False,
        min_value=0.1,
        help_text="TCP 连接超时时间（秒），默认 3 秒，上限 10 秒",
    )

    def validate_timeout(self, value: float) -> float:
        max_timeout = float(getattr(settings, "TCP_PROBE_MAX_TIMEOUT", 10.0))
        if value > max_timeout:
            raise serializers.ValidationError(f"timeout 不能超过 {max_timeout} 秒。")
        return value


class TcpProbeResponseSerializer(serializers.Serializer):
    instance_id = serializers.IntegerField()
    instance_name = serializers.CharField()
    host = serializers.CharField()
    port = serializers.IntegerField()
    reachable = serializers.BooleanField()
    latency_ms = serializers.FloatField()
    error = serializers.CharField(allow_blank=True)
    probed_at = serializers.DateTimeField()


class PasswordRotationLogSerializer(serializers.ModelSerializer):
    instance_name = serializers.CharField(source="instance.name", read_only=True)
    has_encrypted_password = serializers.SerializerMethodField()

    class Meta:
        model = PasswordRotationLog
        fields = [
            "id",
            "instance",
            "instance_name",
            "username",
            "has_encrypted_password",
            "trigger_source",
            "status",
            "error_message",
            "rotated_at",
        ]
        read_only_fields = fields

    @extend_schema_field(bool)
    def get_has_encrypted_password(self, obj: PasswordRotationLog) -> bool:
        return bool(obj.encrypted_password)


class DailyInstanceStatSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    cluster_name = serializers.CharField(source="cluster.name", read_only=True)

    class Meta:
        model = DailyInstanceStat
        fields = [
            "id",
            "stat_date",
            "department",
            "department_name",
            "cluster",
            "cluster_name",
            "instance_count",
            "active_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class DailyStatCollectRequestSerializer(serializers.Serializer):
    stat_date = serializers.DateField(
        required=False,
        help_text="可选统计日期（YYYY-MM-DD），不传则默认使用当前本地日期",
    )


class DailyStatCollectResponseSerializer(serializers.Serializer):
    stat_date = serializers.DateField()
    groups_recorded = serializers.IntegerField()
    total_instances = serializers.IntegerField()
    stale_deleted = serializers.IntegerField()
