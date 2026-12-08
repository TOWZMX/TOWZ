import uuid

from django.db import models


class UUIDModel(models.Model):
    """Base for every table: UUID primary key and creation timestamp."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
