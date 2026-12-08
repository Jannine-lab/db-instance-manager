import django_filters

from .models import Cluster, DailyInstanceStat, DatabaseInstance


class ClusterFilter(django_filters.FilterSet):
    class Meta:
        model = Cluster
        fields = ["environment", "region"]


class DatabaseInstanceFilter(django_filters.FilterSet):
    class Meta:
        model = DatabaseInstance
        fields = [
            "department",
            "cluster",
            "engine",
            "role",
            "status",
            "last_probe_reachable",
        ]


class DailyInstanceStatFilter(django_filters.FilterSet):
    stat_date_after = django_filters.DateFilter(field_name="stat_date", lookup_expr="gte")
    stat_date_before = django_filters.DateFilter(field_name="stat_date", lookup_expr="lte")

    class Meta:
        model = DailyInstanceStat
        fields = ["stat_date", "department", "cluster"]
