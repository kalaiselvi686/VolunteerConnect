from django.db.models.signals import post_migrate
from django.dispatch import receiver

from .models import SchedulingMutex


@receiver(post_migrate)
def ensure_scheduling_mutex(sender, **kwargs):
    if sender.name == "volunteering":
        SchedulingMutex.objects.get_or_create(pk=1)
