from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """Translate Django ProtectedError into a clean 409 Conflict API response."""
    if isinstance(exc, ProtectedError):
        return Response(
            {
                "detail": "该资源仍被其他数据库实例引用，无法直接删除。请先迁移或删除关联实例。",
                "code": "resource_in_use",
            },
            status=status.HTTP_409_CONFLICT,
        )
    return exception_handler(exc, context)
