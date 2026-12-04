
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from volunteering.models import Event, Shift, User, Zone


class Command(BaseCommand):
    help = "Create VolunteerConnect demo events and shifts."

    def handle(self, *args, **options):
        zone, _ = Zone.objects.get_or_create(
            name="Riverside",
            defaults={
                "description": "Community events along the riverside."
            },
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

        demo_events = [
            {
                "name": "Riverside Community Day",
                "description": "A day of local activities and community connection.",
                "location": "Riverside Park",
                "days": 7,
                "shifts": [
                    ("Welcome Desk", 0, 4),
                    ("Community Garden", 2, 6),
                    ("Pack-down Crew", 4, 3),
                ],
            },
            {
                "name": "Beach Cleanup Drive",
                "description": "Join volunteers to clean and protect our beach.",
                "location": "Marina Beach",
                "days": 9,
                "shifts": [
                    ("Waste Collection", 0, 8),
                    ("Waste Sorting", 1, 5),
                    ("Volunteer Support", 2, 4),
                ],
            },
            {
                "name": "Blood Donation Camp",
                "description": "Support a community blood donation awareness camp.",
                "location": "Community Hall",
                "days": 11,
                "shifts": [
                    ("Registration Desk", 0, 4),
                    ("Donor Assistance", 1, 6),
                    ("Refreshment Team", 2, 4),
                ],
            },
            {
                "name": "Tree Plantation Drive",
                "description": "Help plant trees and create a greener community.",
                "location": "City Park",
                "days": 13,
                "shifts": [
                    ("Planting Team", 0, 8),
                    ("Watering Team", 1, 5),
                    ("Material Support", 2, 4),
                ],
            },
            {
                "name": "Food Donation Drive",
                "description": "Collect and distribute food to people in need.",
                "location": "Town Community Center",
                "days": 15,
                "shifts": [
                    ("Food Collection", 0, 6),
                    ("Food Packing", 1, 8),
                    ("Distribution Team", 2, 6),
                ],
            },
        ]

        for item in demo_events:
            start = timezone.now() + timedelta(days=item["days"])

            event, _ = Event.objects.get_or_create(
                name=item["name"],
                defaults={
                    "description": item["description"],
                    "location": item["location"],
                    "start_at": start,
                    "end_at": start + timedelta(hours=6),
                    "zone": zone,
                    "created_by": admin,
                },
            )

            for title, offset, capacity in item["shifts"]:
                Shift.objects.get_or_create(
                    event=event,
                    title=title,
                    defaults={
                        "starts_at": start + timedelta(hours=offset),
                        "ends_at": start + timedelta(hours=offset + 2),
                        "capacity": capacity,
                    },
                )

        self.stdout.write(
            self.style.SUCCESS(
                "5 demo events and 15 shifts are ready!"
            )
        )
