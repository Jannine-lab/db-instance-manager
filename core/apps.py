from django.apps import AppConfig
from django.db.backends.signals import connection_created


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "公共基础设施"

    def ready(self) -> None:
        from .signals import configure_sqlite_connection

        connection_created.connect(configure_sqlite_connection)
