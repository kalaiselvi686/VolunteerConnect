from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from volunteering.models import Event, Shift, User, Zone


class Command(BaseCommand):
    help = "Create synthetic VolunteerConnect demo data (no passwords are created)."

    def handle(self, *args, **options):
        zone, _ = Zone.objects.get_or_create(
            name="Riverside",
            defaults={"description": "Community events along the riverside."},
        )
        admin, created = User.objects.get_or_create(
            username="demo.organizer",
            defaults={
                "first_name": "Alex",
                "last_name": "Organizer",
                "email": "alex@example.test",
                "role": User.Role.ORGANIZER,
                "zone": zone,
                "is_active": False,
            },
        )
        if created:
            admin.set_unusable_password()
            admin.save(update_fields=["password"])

        start = timezone.now() + timedelta(days=7)
        event, _ = Event.objects.get_or_create(
            name="Riverside Community Day",
            defaults={
                "description": "A day of local activities, food, and community connection.",
                "location": "Riverside Park",
                "start_at": start,
                "end_at": start + timedelta(hours=8),
                "zone": zone,
                "created_by": admin,
            },
        )
        for title, offset, capacity in (
            ("Welcome desk", 0, 4),
            ("Community garden", 2, 6),
            ("Pack-down crew", 6, 3),
        ):
            Shift.objects.get_or_create(
                event=event,
                title=title,
                defaults={
                    "starts_at": start + timedelta(hours=offset),
                    "ends_at": start + timedelta(hours=offset + 2),
                    "capacity": capacity,
                },
            )
        self.stdout.write(self.style.SUCCESS(
            "Demo zone, event, and shifts are ready. Create/login to an account and promote a manager in /admin/."
        ))
