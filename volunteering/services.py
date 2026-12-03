from django.core.exceptions import ValidationError
from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.models import F
from django.utils import timezone
import time

from .models import Assignment, AuditLog, SchedulingMutex


ACTIVE_STATUSES = (Assignment.Status.PENDING, Assignment.Status.APPROVED)


def _lock_schedule():
    if SchedulingMutex.objects.filter(pk=1).update(revision=F("revision") + 1) != 1:
        raise RuntimeError("Scheduling mutex is missing; run database migrations.")


def _retry_sqlite_lock(operation):
    for attempt in range(6):
        try:
            return operation()
        except OperationalError as exc:
            if (
                connection.vendor != "sqlite"
                or "locked" not in str(exc).lower()
                or attempt == 5
            ):
                raise
            time.sleep(0.01 * (2 ** attempt))


def _state(assignment):
    if assignment is None:
        return {}
    return {
        "assignment_id": assignment.pk,
        "volunteer": assignment.volunteer.username,
        "shift": assignment.shift_id,
        "status": assignment.status,
    }


def request_assignment(actor, volunteer, shift):
    """Create or reactivate one assignment after serialized conflict/capacity checks."""
    audit_context = {
        "old_state": {},
        "new_state": {
            "volunteer_id": volunteer.pk,
            "shift_id": shift.pk,
            "status": Assignment.Status.PENDING,
        },
    }

    def create_request():
        with transaction.atomic():
            _lock_schedule()
            target_shift = type(shift).objects.select_for_update().select_related("event").get(pk=shift.pk)
            if target_shift.ends_at <= timezone.now():
                raise ValidationError("This shift has already ended.")
            existing = Assignment.objects.select_for_update().filter(
                volunteer=volunteer, shift=target_shift
            ).first()
            audit_context["old_state"] = _state(existing)
            audit_context["new_state"]["assignment_id"] = existing.pk if existing else None
            if existing and existing.status in ACTIVE_STATUSES:
                raise ValidationError("This volunteer already has an active request for this shift.")

            conflict = Assignment.objects.filter(
                volunteer=volunteer,
                status__in=ACTIVE_STATUSES,
                shift__starts_at__lt=target_shift.ends_at,
                shift__ends_at__gt=target_shift.starts_at,
            )
            if existing:
                conflict = conflict.exclude(pk=existing.pk)
            if conflict.exists():
                conflicting_assignment = conflict.select_related("volunteer").first()
                audit_context["old_state"] = _state(conflicting_assignment)
                raise ValidationError("This volunteer already has an overlapping shift.")

            filled = Assignment.objects.filter(shift=target_shift, status__in=ACTIVE_STATUSES).count()
            if filled >= target_shift.capacity:
                raise ValidationError("This shift has no vacancies remaining.")

            old_state = _state(existing)
            if existing:
                existing.status = Assignment.Status.PENDING
                existing.requested_at = timezone.now()
                existing.reviewed_by = None
                existing.reviewed_at = None
                existing.save(update_fields=["status", "requested_at", "reviewed_by", "reviewed_at", "updated_at"])
                assignment = existing
            else:
                assignment = Assignment.objects.create(volunteer=volunteer, shift=target_shift)
            AuditLog.objects.create(
                actor=actor,
                assignment=assignment,
                shift=target_shift,
                action="ASSIGNMENT_REQUEST",
                old_state=old_state,
                new_state=_state(assignment),
                result="accepted",
            )
            return assignment

    try:
        return _retry_sqlite_lock(create_request)
    except ValidationError as exc:
        AuditLog.objects.create(
            actor=actor,
            shift=shift,
            action="ASSIGNMENT_REQUEST",
            old_state=audit_context["old_state"],
            new_state=audit_context["new_state"],
            result=f"rejected: {exc.messages[0]}",
        )
        raise
    except IntegrityError as exc:
        AuditLog.objects.create(
            actor=actor,
            shift=shift,
            action="ASSIGNMENT_REQUEST",
            old_state=audit_context["old_state"],
            new_state=audit_context["new_state"],
            result="rejected: assignment already exists",
        )
        raise ValidationError("This volunteer already has an assignment record for this shift.") from exc


def transition_assignment(actor, assignment_id, action):
    targets = {
        "approve": Assignment.Status.APPROVED,
        "reject": Assignment.Status.REJECTED,
        "withdraw": Assignment.Status.WITHDRAWN,
    }
    if action not in targets:
        raise ValidationError("Unsupported assignment action.")
    assignment = None

    def transition():
        nonlocal assignment
        with transaction.atomic():
            _lock_schedule()
            assignment = Assignment.objects.select_for_update().select_related(
                "shift", "volunteer"
            ).get(pk=assignment_id)
            if assignment.status not in ACTIVE_STATUSES:
                raise ValidationError("Only pending or approved assignments can be changed.")
            if action in ("approve", "reject") and assignment.status != Assignment.Status.PENDING:
                raise ValidationError("Only pending requests can be approved or rejected.")
            old_state = _state(assignment)
            assignment.status = targets[action]
            assignment.reviewed_by = actor
            assignment.reviewed_at = timezone.now()
            assignment.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
            AuditLog.objects.create(
                actor=actor,
                assignment=assignment,
                shift=assignment.shift,
                action=f"ASSIGNMENT_{action.upper()}",
                old_state=old_state,
                new_state=_state(assignment),
                result="accepted",
            )
            return assignment

    try:
        return _retry_sqlite_lock(transition)
    except (ValidationError, Assignment.DoesNotExist) as exc:
        message = exc.messages[0] if isinstance(exc, ValidationError) else "Assignment was not found."
        AuditLog.objects.create(
            actor=actor,
            assignment=assignment,
            shift=assignment.shift if assignment else None,
            action=f"ASSIGNMENT_{action.upper()}",
            old_state=_state(assignment),
            new_state={},
            result=f"rejected: {message}",
        )
        raise ValidationError(message) from exc
