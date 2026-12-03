from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .models import Assignment, AuditLog, Event, Shift, Zone
from .services import request_assignment, transition_assignment


User = get_user_model()


class VolunteerConnectTestCase(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name="Central")
        self.organizer = User.objects.create_user(
            username="organizer", password="StrongPass123!", role=User.Role.ORGANIZER
        )
        self.volunteer = User.objects.create_user(
            username="volunteer", password="StrongPass123!", role=User.Role.VOLUNTEER,
            zone=self.zone, email="volunteer@example.test"
        )
        self.other_volunteer = User.objects.create_user(
            username="volunteer2", password="StrongPass123!", role=User.Role.VOLUNTEER, zone=self.zone
        )
        start = timezone.now() + timedelta(days=4)
        self.event = Event.objects.create(
            name="Community Day", location="Central Park", start_at=start,
            end_at=start + timedelta(hours=8), zone=self.zone, created_by=self.organizer,
        )
        self.shift = Shift.objects.create(
            event=self.event, title="Welcome", starts_at=start,
            ends_at=start + timedelta(hours=2), capacity=2,
        )

    def test_login_redirects_to_dashboard_and_role_permissions_apply(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('dashboard')}")
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("events")).status_code, 200)
        self.assertEqual(self.client.get(reverse("shifts")).status_code, 200)
        self.assertEqual(self.client.get(reverse("assignments")).status_code, 200)
        self.assertEqual(self.client.get(reverse("audit")).status_code, 200)
        self.assertEqual(self.client.get(reverse("volunteers")).status_code, 403)
        self.assertEqual(self.client.post(reverse("event-create")).status_code, 403)

    def test_registration_always_creates_volunteer_role(self):
        response = self.client.post(reverse("register"), self.registration_data())
        self.assertRedirects(response, reverse("dashboard"))
        user = User.objects.get(username="new.person")
        self.assertEqual(user.role, User.Role.VOLUNTEER)
        self.assertTrue(user.check_password(self.registration_data()["password1"]))
        self.assertNotEqual(user.password, self.registration_data()["password1"])
        self.assertTrue(identify_hasher(user.password).algorithm)

    def registration_data(self):
        return {
            "username": "new.person",
            "first_name": "New",
            "last_name": "Person",
            "email": "new@example.test",
            "phone": "",
            "password1": "A-very-strong-password-2026",
            "password2": "A-very-strong-password-2026",
            "role": User.Role.ADMINISTRATOR,
        }

    def test_registration_logout_and_login_with_email_then_username(self):
        self.assertContains(self.client.get(reverse("login")), "Username or email")
        registration = self.client.post(reverse("register"), self.registration_data())
        self.assertRedirects(registration, reverse("dashboard"))
        user = User.objects.get(username="new.person")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(user.email, "new@example.test")
        self.assertTrue(user.check_password(self.registration_data()["password1"]))
        self.assertNotEqual(user.password, self.registration_data()["password1"])
        self.assertTrue(identify_hasher(user.password).algorithm)

        logout = self.client.post(reverse("logout"))
        self.assertRedirects(logout, reverse("login"))
        email_login = self.client.post(reverse("login"), {
            "username": "NEW@example.test",
            "password": self.registration_data()["password1"],
        })
        self.assertRedirects(email_login, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

        self.client.post(reverse("logout"))
        username_login = self.client.post(reverse("login"), {
            "username": user.username,
            "password": self.registration_data()["password1"],
        })
        self.assertRedirects(username_login, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_registration_rejects_duplicate_email_case_insensitively(self):
        User.objects.create_user(
            username="existing", email="Taken@example.test", password="StrongPass123!"
        )
        data = self.registration_data()
        data["email"] = "taken@EXAMPLE.test"
        response = self.client.post(reverse("register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email address already exists.")

    def test_organizer_can_create_event_and_volunteer(self):
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(reverse("shifts")).status_code, 200)
        self.assertEqual(self.client.get(reverse("events")).status_code, 200)
        event_day = timezone.localtime(timezone.now() + timedelta(days=10))
        response = self.client.post(reverse("event-create"), {
            "name": "Food Drive",
            "description": "Pack grocery kits",
            "location": "Town Hall",
            "start_at": event_day.strftime("%Y-%m-%dT%H:%M"),
            "end_at": (event_day + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"),
            "zone": self.zone.pk,
        })
        self.assertRedirects(response, reverse("events"))
        self.assertTrue(Event.objects.filter(name="Food Drive").exists())

        response = self.client.post(reverse("volunteer-create"), {
            "username": "managed.volunteer",
            "first_name": "Managed",
            "last_name": "Volunteer",
            "email": "managed@example.test",
            "phone": "555-0101",
            "zone": self.zone.pk,
            "password1": "A-very-strong-password-2026",
            "password2": "A-very-strong-password-2026",
        })
        self.assertRedirects(response, reverse("volunteers"))
        self.assertEqual(User.objects.get(username="managed.volunteer").role, User.Role.VOLUNTEER)

    def test_event_and_shift_edit_workflows_persist_updates(self):
        self.client.force_login(self.organizer)
        event_response = self.client.post(reverse("event-edit", args=[self.event.pk]), {
            "name": "Community Day Updated",
            "description": "Updated event details",
            "location": "Central Green",
            "start_at": timezone.localtime(self.event.start_at).strftime("%Y-%m-%dT%H:%M"),
            "end_at": timezone.localtime(self.event.end_at).strftime("%Y-%m-%dT%H:%M"),
            "zone": self.zone.pk,
        })
        self.assertRedirects(event_response, reverse("events"))
        self.event.refresh_from_db()
        self.assertEqual(self.event.name, "Community Day Updated")

        shift_response = self.client.post(reverse("shift-edit", args=[self.shift.pk]), {
            "event": self.event.pk,
            "title": "Welcome desk",
            "starts_at": timezone.localtime(self.shift.starts_at).strftime("%Y-%m-%dT%H:%M"),
            "ends_at": timezone.localtime(self.shift.ends_at).strftime("%Y-%m-%dT%H:%M"),
            "capacity": 4,
            "instructions": "Check in at the main tent",
        })
        self.assertRedirects(shift_response, reverse("shifts"))
        self.shift.refresh_from_db()
        self.assertEqual(self.shift.title, "Welcome desk")
        self.assertEqual(self.shift.capacity, 4)

    def test_volunteer_edit_without_password_keeps_existing_password(self):
        self.client.force_login(self.organizer)
        response = self.client.post(reverse("volunteer-edit", args=[self.volunteer.pk]), {
            "username": self.volunteer.username,
            "first_name": "Updated",
            "last_name": "",
            "email": self.volunteer.email,
            "phone": "",
            "zone": self.zone.pk,
            "password1": "",
            "password2": "",
        })
        self.assertRedirects(response, reverse("volunteers"))
        self.volunteer.refresh_from_db()
        self.assertTrue(self.volunteer.check_password("StrongPass123!"))
        self.assertEqual(self.volunteer.first_name, "Updated")

    def test_volunteer_requests_shift_and_cannot_submit_another_volunteer(self):
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("assignment-request"), {
            "shift": self.shift.pk, "volunteer": self.other_volunteer.pk,
        })
        self.assertRedirects(response, reverse("shifts"))
        self.assertEqual(Assignment.objects.get().volunteer, self.volunteer)

        response = self.client.post(reverse("assignment-request"), {"shift": self.shift.pk})
        self.assertRedirects(response, reverse("shifts"))
        assignment = Assignment.objects.get()
        self.assertEqual(assignment.volunteer, self.volunteer)
        self.assertEqual(assignment.status, Assignment.Status.PENDING)

    def test_assignment_rejects_duplicate_and_overlapping_shifts(self):
        request_assignment(self.volunteer, self.volunteer, self.shift)
        with self.assertRaisesMessage(ValidationError, "already has an active request"):
            request_assignment(self.volunteer, self.volunteer, self.shift)
        overlapping = Shift.objects.create(
            event=self.event, title="Overlapping role",
            starts_at=self.shift.starts_at + timedelta(minutes=45),
            ends_at=self.shift.ends_at + timedelta(minutes=45), capacity=5,
        )
        with self.assertRaisesMessage(ValidationError, "overlapping shift"):
            request_assignment(self.volunteer, self.volunteer, overlapping)
        self.assertEqual(Assignment.objects.filter(status=Assignment.Status.PENDING).count(), 1)
        self.assertTrue(AuditLog.objects.filter(result__startswith="rejected:").exists())

    def test_capacity_is_enforced_and_withdrawal_releases_a_position(self):
        self.shift.capacity = 1
        self.shift.save()
        first = request_assignment(self.volunteer, self.volunteer, self.shift)
        with self.assertRaisesMessage(ValidationError, "no vacancies"):
            request_assignment(self.other_volunteer, self.other_volunteer, self.shift)
        transition_assignment(self.organizer, first.pk, "approve")
        transition_assignment(self.volunteer, first.pk, "withdraw")
        next_assignment = request_assignment(self.other_volunteer, self.other_volunteer, self.shift)
        self.assertEqual(next_assignment.status, Assignment.Status.PENDING)
        self.assertEqual(AuditLog.objects.filter(assignment=first).count(), 3)
        self.assertEqual(AuditLog.objects.filter(action="ASSIGNMENT_REQUEST", result__startswith="rejected:").count(), 1)

    def test_failed_and_successful_transitions_are_audited(self):
        assignment = request_assignment(self.volunteer, self.volunteer, self.shift)
        transition_assignment(self.organizer, assignment.pk, "approve")
        with self.assertRaisesMessage(ValidationError, "Only pending requests"):
            transition_assignment(self.organizer, assignment.pk, "reject")
        logs = AuditLog.objects.filter(assignment=assignment).order_by("created_at")
        self.assertEqual(logs.count(), 3)
        self.assertEqual(logs[1].old_state["status"], Assignment.Status.PENDING)
        self.assertEqual(logs[1].new_state["status"], Assignment.Status.APPROVED)
        self.assertTrue(logs[2].result.startswith("rejected:"))

    def test_dashboard_polling_returns_database_counts_and_requires_login(self):
        unauthenticated = self.client.get(reverse("dashboard-data"))
        self.assertEqual(unauthenticated.status_code, 302)
        request_assignment(self.volunteer, self.volunteer, self.shift)
        self.client.force_login(self.organizer)
        response = self.client.get(reverse("dashboard-data"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["upcoming_shifts"], 1)
        self.assertEqual(payload["open_positions"], 1)
        self.assertEqual(payload["active_assignments"], 1)
        self.assertEqual(payload["pending_approvals"], 1)
        self.assertIn("updated_at", payload)

    def test_csrf_is_required_for_assignment_changes(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.volunteer)
        response = csrf_client.post(reverse("assignment-request"), {"shift": self.shift.pk})
        self.assertEqual(response.status_code, 403)

    def test_zone_lead_cannot_manage_out_of_zone_event(self):
        other_zone = Zone.objects.create(name="Harbor")
        lead = User.objects.create_user(
            username="lead", password="StrongPass123!", role=User.Role.ZONE_LEAD, zone=other_zone
        )
        self.client.force_login(lead)
        self.assertEqual(self.client.get(reverse("event-edit", args=[self.event.pk])).status_code, 403)


class ConcurrentAssignmentTest(TransactionTestCase):
    reset_sequences = True

    def test_two_simultaneous_requests_cannot_overfill_a_single_slot(self):
        zone = Zone.objects.create(name="Concurrency")
        organizer = User.objects.create_user(username="org", password="pass", role=User.Role.ORGANIZER)
        volunteer_a = User.objects.create_user(username="race-a", password="pass", role=User.Role.VOLUNTEER)
        volunteer_b = User.objects.create_user(username="race-b", password="pass", role=User.Role.VOLUNTEER)
        starts_at = timezone.now() + timedelta(days=3)
        event = Event.objects.create(
            name="Race event", location="Test", start_at=starts_at,
            end_at=starts_at + timedelta(hours=4), zone=zone, created_by=organizer,
        )
        shift = Shift.objects.create(
            event=event, title="One slot", starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1), capacity=1,
        )
        barrier = Barrier(2)

        def attempt(user_id):
            close_old_connections()
            try:
                actor = User.objects.get(pk=user_id)
                volunteer = User.objects.get(pk=user_id)
                target_shift = Shift.objects.get(pk=shift.pk)
                barrier.wait(timeout=5)
                try:
                    request_assignment(actor, volunteer, target_shift)
                    return "accepted"
                except ValidationError:
                    return "rejected"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, [volunteer_a.pk, volunteer_b.pk]))
        self.assertCountEqual(results, ["accepted", "rejected"])
        self.assertEqual(
            Assignment.objects.filter(shift=shift, status__in=[
                Assignment.Status.PENDING, Assignment.Status.APPROVED
            ]).count(),
            1,
        )
