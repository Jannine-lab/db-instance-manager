from rest_framework.routers import DefaultRouter

from .views import (
    ClusterViewSet,
    DailyInstanceStatViewSet,
    DatabaseInstanceViewSet,
    DepartmentViewSet,
)

router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("clusters", ClusterViewSet, basename="cluster")
router.register("instances", DatabaseInstanceViewSet, basename="instance")
router.register("stats/daily", DailyInstanceStatViewSet, basename="daily-stat")

urlpatterns = router.urls
