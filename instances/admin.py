from django.contrib import admin

from .models import (
    Cluster,
    DailyInstanceStat,
    DatabaseInstance,
    Department,
    PasswordRotationLog,
)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "code", "owner", "created_at")
    search_fields = ("name", "code", "owner")


@admin.register(Cluster)
class ClusterAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "code", "environment", "region", "created_at")
    list_filter = ("environment", "region")
    search_fields = ("name", "code")


@admin.register(DatabaseInstance)
class DatabaseInstanceAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "engine",
        "host",
        "port",
        "department",
        "cluster",
        "status",
        "last_probe_reachable",
        "password_rotated_at",
    )
    list_filter = ("engine", "status", "role", "department", "cluster")
    search_fields = ("name", "host", "username")
    # Never display decrypted passwords in Django Admin list/detail pages.
    exclude = ("password",)
    readonly_fields = (
        "password_rotated_at",
        "last_probe_reachable",
        "last_probe_latency_ms",
        "last_probed_at",
        "created_at",
        "updated_at",
    )


@admin.register(PasswordRotationLog)
class PasswordRotationLogAdmin(admin.ModelAdmin):
    list_display = ("id", "instance", "username", "trigger_source", "status", "rotated_at")
    list_filter = ("trigger_source", "status")
    search_fields = ("instance__name", "username")
    exclude = ("encrypted_password",)
    readonly_fields = ("instance", "username", "trigger_source", "status", "error_message", "rotated_at")


@admin.register(DailyInstanceStat)
class DailyInstanceStatAdmin(admin.ModelAdmin):
    list_display = ("id", "stat_date", "department", "cluster", "instance_count", "active_count")
    list_filter = ("stat_date", "department", "cluster")
