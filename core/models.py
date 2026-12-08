from django.db import models


class TimestampedModel(models.Model):
    """Abstract base model adding automatic creation and modification timestamps."""

    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        abstract = True
