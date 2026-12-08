from django.conf import settings
from django.db.models import Count
from django.shortcuts import render
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .filters import ClusterFilter, DailyInstanceStatFilter, DatabaseInstanceFilter
from .models import (
    Cluster,
    DailyInstanceStat,
    DatabaseInstance,
    Department,
    PasswordRotationLog,
)
from .serializers import (
    ClusterSerializer,
    DailyInstanceStatSerializer,
    DailyStatCollectRequestSerializer,
    DailyStatCollectResponseSerializer,
    DatabaseInstanceSerializer,
    DepartmentSerializer,
    PasswordRotationLogSerializer,
    TcpProbeRequestSerializer,
    TcpProbeResponseSerializer,
)
from .services import (
    collect_daily_stats,
    probe_instance,
    rotate_instance_password,
)


def dashboard_view(request):
    """Render the interactive visual management console."""
    return render(
        request,
        "instances/dashboard.html",
        {
            "slow_request_threshold_ms": float(getattr(settings, "SLOW_REQUEST_THRESHOLD_MS", 500.0)),
            "tcp_probe_default_timeout": float(getattr(settings, "TCP_PROBE_DEFAULT_TIMEOUT", 3.0)),
            "tcp_probe_max_timeout": float(getattr(settings, "TCP_PROBE_MAX_TIMEOUT", 10.0)),
        },
    )


class DepartmentViewSet(viewsets.ModelViewSet):
    """部门资源增删改查接口。"""

    serializer_class = DepartmentSerializer
    search_fields = ["name", "code", "owner"]
    ordering_fields = ["id", "name", "created_at"]

    def get_queryset(self):
        return Department.objects.annotate(
            annotated_instance_count=Count("instances"),
        ).order_by("id")


class ClusterViewSet(viewsets.ModelViewSet):
    """数据库集群资源增删改查接口。"""

    serializer_class = ClusterSerializer
    filterset_class = ClusterFilter
    search_fields = ["name", "code", "region"]
    ordering_fields = ["id", "name", "environment", "created_at"]

    def get_queryset(self):
        return Cluster.objects.annotate(
            annotated_instance_count=Count("instances"),
        ).order_by("id")


class DatabaseInstanceViewSet(viewsets.ModelViewSet):
    """数据库实例增删改查、TCP 端口可达探测及密码轮换管理接口。"""

    queryset = DatabaseInstance.objects.select_related("department", "cluster").order_by("id")
    serializer_class = DatabaseInstanceSerializer
    filterset_class = DatabaseInstanceFilter
    search_fields = ["name", "host", "username"]
    ordering_fields = [
        "id",
        "name",
        "port",
        "created_at",
        "last_probed_at",
        "password_rotated_at",
    ]

    @extend_schema(
        summary="探测数据库实例 TCP 端口是否可达",
        request=TcpProbeRequestSerializer,
        responses={200: TcpProbeResponseSerializer},
    )
    @action(detail=True, methods=["post"], url_path="probe")
    def probe(self, request, pk=None):
        instance = self.get_object()
        req_serializer = TcpProbeRequestSerializer(data=request.data)
        req_serializer.is_valid(raise_exception=True)

        timeout = req_serializer.validated_data.get("timeout")
        result = probe_instance(instance, timeout=timeout, persist=True)

        resp_serializer = TcpProbeResponseSerializer(
            {
                "instance_id": instance.id,
                "instance_name": instance.name,
                "host": result.host,
                "port": result.port,
                "reachable": result.reachable,
                "latency_ms": result.latency_ms,
                "error": result.error,
                "probed_at": result.probed_at,
            }
        )
        return Response(resp_serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="手动触发单个数据库实例密码轮换",
        request=None,
        responses={200: PasswordRotationLogSerializer},
    )
    @action(detail=True, methods=["post"], url_path="rotate-password")
    def rotate_password(self, request, pk=None):
        instance = self.get_object()
        log = rotate_instance_password(
            instance,
            trigger_source=PasswordRotationLog.TriggerSource.MANUAL,
        )
        resp_status = (
            status.HTTP_200_OK
            if log.status == PasswordRotationLog.Status.SUCCESS
            else status.HTTP_502_BAD_GATEWAY
        )
        return Response(PasswordRotationLogSerializer(log).data, status=resp_status)

    @extend_schema(
        summary="查询数据库实例的密码轮换审计记录",
        responses={200: PasswordRotationLogSerializer(many=True)},
    )
    @action(detail=True, methods=["get"], url_path="rotation-logs")
    def rotation_logs(self, request, pk=None):
        instance = self.get_object()
        queryset = instance.rotation_logs.select_related("instance").order_by("-rotated_at", "-id")
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = PasswordRotationLogSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = PasswordRotationLogSerializer(queryset, many=True)
        return Response(serializer.data)


class DailyInstanceStatViewSet(viewsets.ReadOnlyModelViewSet):
    """按部门和集群维度查询每日数据库实例统计数据。"""

    queryset = DailyInstanceStat.objects.select_related("department", "cluster").order_by(
        "-stat_date",
        "department_id",
        "cluster_id",
    )
    serializer_class = DailyInstanceStatSerializer
    filterset_class = DailyInstanceStatFilter
    ordering_fields = ["stat_date", "instance_count", "active_count"]

    @extend_schema(
        summary="手动触发每日实例统计收集（幂等，可用于补跑验证）",
        request=DailyStatCollectRequestSerializer,
        responses={200: DailyStatCollectResponseSerializer},
    )
    @action(detail=False, methods=["post"], url_path="collect")
    def collect(self, request):
        req_serializer = DailyStatCollectRequestSerializer(data=request.data)
        req_serializer.is_valid(raise_exception=True)
        stat_date = req_serializer.validated_data.get("stat_date")
        summary = collect_daily_stats(stat_date=stat_date)
        return Response(summary, status=status.HTTP_200_OK)
