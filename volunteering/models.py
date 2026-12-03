from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class Zone(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        VOLUNTEER = "VOLUNTEER", "Volunteer"
        ORGANIZER = "ORGANIZER", "Organizer"
        ZONE_LEAD = "ZONE_LEAD", "Zone Lead"
        ADMINISTRATOR = "ADMINISTRATOR", "Administrator"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VOLUNTEER)
    phone = models.CharField(max_length=30, blank=True)
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL, related_name="members")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="unique_nonempty_user_email_ci",
            ),
        ]

    def __str__(self):
        return self.get_full_name() or self.username


class Event(models.Model):
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=200)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    zone = models.ForeignKey(Zone, on_delete=models.PROTECT, related_name="events")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_events")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_at", "name"]

    def clean(self):
        if self.start_at and self.end_at and self.end_at <= self.start_at:
            raise ValidationError({"end_at": "Event end must be after its start."})
        if self.pk and self.start_at and self.end_at:
            shifts = self.shifts.all()
            if shifts.filter(starts_at__lt=self.start_at).exists() or shifts.filter(ends_at__gt=self.end_at).exists():
                raise ValidationError("Event dates cannot exclude any of its scheduled shifts.")

    def __str__(self):
        return self.name


class Shift(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="shifts")
    title = models.CharField(max_length=120)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    instructions = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(condition=Q(capacity__gt=0), name="shift_capacity_positive"),
        ]

    def clean(self):
        errors = {}
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "Shift end must be after its start."
        if self.event_id and self.starts_at and self.ends_at:
            event = self.event
            if self.starts_at < event.start_at or self.ends_at > event.end_at:
                errors["starts_at"] = "Shift must be within its event's dates and times."
        if self.pk and self.capacity:
            active_count = self.assignments.filter(
                status__in=[Assignment.Status.PENDING, Assignment.Status.APPROVED]
            ).count()
            if self.capacity < active_count:
                errors["capacity"] = "Capacity cannot be lower than active assignments."
        if errors:
            raise ValidationError(errors)

    @property
    def filled_positions(self):
        return self.assignments.filter(
            status__in=[Assignment.Status.PENDING, Assignment.Status.APPROVED]
        ).count()

    @property
    def vacancies(self):
        return max(0, self.capacity - self.filled_positions)

    def __str__(self):
        return f"{self.event.name} - {self.title}"


class Assignment(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    volunteer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assignments"
    )
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="assignments")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    requested_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="reviewed_assignments",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        constraints = [
            models.UniqueConstraint(fields=["volunteer", "shift"], name="unique_volunteer_shift"),
        ]

    def __str__(self):
        return f"{self.volunteer} - {self.shift} ({self.get_status_display()})"


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="audit_actions"
    )
    assignment = models.ForeignKey(
        Assignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries"
    )
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries")
    action = models.CharField(max_length=40)
    old_state = models.JSONField(default=dict)
    new_state = models.JSONField(default=dict)
    result = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action}: {self.result}"


class SchedulingMutex(models.Model):
    key = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    revision = models.PositiveBigIntegerField(default=0)

    class Meta:
        verbose_name = "Scheduling mutex"
