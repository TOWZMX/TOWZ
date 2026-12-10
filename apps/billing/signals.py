"""Release held payouts the moment an owner saves a CLABE."""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.accounts.models import Organizacion


@receiver(post_save, sender=Organizacion)
def liberar_pagos_retenidos(sender, instance, **kwargs):
    if not instance.clabe_interbancaria:
        return
    from . import payouts

    transaction.on_commit(lambda: payouts.liberar_retenidos(instance))
