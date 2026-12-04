
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    AssignmentRequestForm,
    EventForm,
    RegistrationForm,
    ShiftForm,
    UserRoleForm,
    VolunteerForm,
)
from .models import Assignment, AuditLog, Event, Shift, User, Zone
from .services import request_assignment, transition_assignment


MANAGERS = (
    User.Role.ORGANIZER,
    User.Role.ZONE_LEAD,
    User.Role.ADMINISTRATOR,
)

EVENT_MANAGERS = (
    User.Role.ORGANIZER,
    User.Role.ZONE_LEAD,
    User.Role.ADMINISTRATOR,
)


def has_role(user, *roles):
    return user.is_authenticated and (
        user.is_superuser or user.role in roles
    )


def is_administrator(user):
    return user.is_authenticated and (
        user.is_superuser or user.role == User.Role.ADMINISTRATOR
    )


def can_manage_zone(user, zone):
    if user.is_superuser or user.role in (
        User.Role.ORGANIZER,
        User.Role.ADMINISTRATOR,
    ):
        return True

    return (
        user.role == User.Role.ZONE_LEAD
        and user.zone_id == zone
    )


def _event_queryset(user):
    events = (
        Event.objects.select_related("zone", "created_by")
        .annotate(shift_count=Count("shifts"))
    )

    if user.role == User.Role.ZONE_LEAD and not user.is_superuser:
        events = events.filter(zone=user.zone)

    return events


def _visible_assignments(user):
    assignments = Assignment.objects.select_related(
        "volunteer",
        "shift",
        "shift__event",
    )

    if user.role == User.Role.ZONE_LEAD and not user.is_superuser:
        assignments = assignments.filter(
            shift__event__zone=user.zone
        )
    elif user.role == User.Role.VOLUNTEER and not user.is_superuser:
        assignments = assignments.filter(volunteer=user)

    return assignments


@login_required
def dashboard(request):
    now = timezone.now()

    events = (
        Event.objects.filter(end_at__gte=now)
        .select_related("zone")
        .order_by("start_at")
    )

    shifts = (
        Shift.objects.filter(ends_at__gte=now)
        .select_related("event", "event__zone")
        .order_by("starts_at")
    )

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        events = events.filter(zone=request.user.zone)
        shifts = shifts.filter(event__zone=request.user.zone)

    elif request.user.role == User.Role.VOLUNTEER and not request.user.is_superuser:
        shifts = shifts.exclude(
            assignments__volunteer=request.user,
            assignments__status__in=[
                Assignment.Status.PENDING,
                Assignment.Status.APPROVED,
            ],
        )

    return render(
        request,
        "volunteering/dashboard.html",
        {
            "events": events[:5],
            "shifts": shifts[:6],
            "can_manage": has_role(request.user, *MANAGERS),
            "assignments": _visible_assignments(request.user)[:6],
        },
    )


@login_required
@require_GET
def dashboard_data(request):
    shifts = Shift.objects.filter(ends_at__gte=timezone.now())

    assignments = Assignment.objects.filter(
        status__in=[
            Assignment.Status.PENDING,
            Assignment.Status.APPROVED,
        ]
    )

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        shifts = shifts.filter(event__zone=request.user.zone)
        assignments = assignments.filter(
            shift__event__zone=request.user.zone
        )

    elif request.user.role == User.Role.VOLUNTEER and not request.user.is_superuser:
        assignments = assignments.filter(volunteer=request.user)

    payload = {
        "upcoming_shifts": shifts.count(),
        "open_positions": sum(
            max(0, shift.capacity - shift.filled_positions)
            for shift in shifts
        ),
        "active_assignments": assignments.count(),
        "pending_approvals": (
            assignments.filter(
                status=Assignment.Status.PENDING
            ).count()
            if has_role(request.user, *MANAGERS)
            else None
        ),
        "updated_at": timezone.localtime().isoformat(
            timespec="seconds"
        ),
    }

    return JsonResponse(payload)


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    form = RegistrationForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)

        messages.success(
            request,
            "Your volunteer account is ready.",
        )

        return redirect("dashboard")

    return render(
        request,
        "registration/register.html",
        {"form": form},
    )


@login_required
def event_list(request):
    return render(
        request,
        "volunteering/events.html",
        {
            "events": _event_queryset(request.user),
            "can_manage": has_role(
                request.user,
                *EVENT_MANAGERS,
            ),
        },
    )


@login_required
def event_create(request):
    if not has_role(request.user, *EVENT_MANAGERS):
        raise PermissionDenied

    zone = (
        request.user.zone
        if request.user.role == User.Role.ZONE_LEAD
        and not request.user.is_superuser
        else None
    )

    form = EventForm(
        request.POST or None,
        zone=zone,
    )

    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)

        if zone and event.zone_id != zone.pk:
            raise PermissionDenied

        event.created_by = request.user
        event.save()

        messages.success(request, "Event created.")
        return redirect("events")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": "Create event",
        },
    )


@login_required
def event_edit(request, pk):
    event = get_object_or_404(Event, pk=pk)

    if not can_manage_zone(request.user, event.zone_id):
        raise PermissionDenied

    zone = (
        request.user.zone
        if request.user.role == User.Role.ZONE_LEAD
        and not request.user.is_superuser
        else None
    )

    form = EventForm(
        request.POST or None,
        instance=event,
        zone=zone,
    )

    if request.method == "POST" and form.is_valid():
        form.save()

        messages.success(request, "Event updated.")
        return redirect("events")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": "Edit event",
        },
    )


@login_required
@require_POST
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk)

    if not can_manage_zone(request.user, event.zone_id):
        raise PermissionDenied

    from django.db.models import ProtectedError

    try:
        event.delete()
    except ProtectedError:
        messages.error(
            request,
            "This event has assignment history and cannot be deleted.",
        )
    else:
        messages.success(request, "Event deleted.")

    return redirect("events")


@login_required
def shift_list(request):
    shifts = Shift.objects.select_related(
        "event",
        "event__zone",
    )

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        shifts = shifts.filter(event__zone=request.user.zone)

    elif request.user.role == User.Role.VOLUNTEER and not request.user.is_superuser:
        shifts = shifts.filter(ends_at__gte=timezone.now())

    return render(
        request,
        "volunteering/shifts.html",
        {
            "shifts": shifts,
            "can_manage": has_role(
                request.user,
                *EVENT_MANAGERS,
            ),
            "request_form": AssignmentRequestForm(
                user=request.user
            ),
        },
    )


@login_required
def shift_create(request):
    if not has_role(request.user, *EVENT_MANAGERS):
        raise PermissionDenied

    events = _event_queryset(request.user)

    form = ShiftForm(
        request.POST or None,
        events=events,
    )

    if request.method == "POST" and form.is_valid():
        shift = form.save(commit=False)

        if not can_manage_zone(
            request.user,
            shift.event.zone_id,
        ):
            raise PermissionDenied

        shift.full_clean()
        shift.save()

        messages.success(request, "Shift created.")
        return redirect("shifts")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": "Create shift",
        },
    )


@login_required
def shift_edit(request, pk):
    shift = get_object_or_404(
        Shift.objects.select_related("event__zone"),
        pk=pk,
    )

    if not can_manage_zone(
        request.user,
        shift.event.zone_id,
    ):
        raise PermissionDenied

    events = _event_queryset(request.user)

    form = ShiftForm(
        request.POST or None,
        instance=shift,
        events=events,
    )

    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)

        if not can_manage_zone(
            request.user,
            updated.event.zone_id,
        ):
            raise PermissionDenied

        if updated.capacity < shift.filled_positions:
            form.add_error(
                "capacity",
                "Capacity cannot be lower than the number of active assignments.",
            )
        else:
            updated.full_clean()
            updated.save()

            messages.success(request, "Shift updated.")
            return redirect("shifts")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": "Edit shift",
        },
    )


@login_required
def volunteer_list(request):
    if not has_role(request.user, *MANAGERS):
        raise PermissionDenied

    volunteers = (
        User.objects.filter(role=User.Role.VOLUNTEER)
        .select_related("zone")
        .order_by("first_name", "username")
    )

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        volunteers = volunteers.filter(zone=request.user.zone)

    return render(
        request,
        "volunteering/volunteers.html",
        {"volunteers": volunteers},
    )


@login_required
def volunteer_create(request):
    if not has_role(request.user, *MANAGERS):
        raise PermissionDenied

    form = VolunteerForm(request.POST or None)

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        form.fields["zone"].queryset = Zone.objects.filter(
            pk=request.user.zone_id
        )
        form.fields["zone"].initial = request.user.zone

    if request.method == "POST" and form.is_valid():
        volunteer = form.save()

        if (
            request.user.role == User.Role.ZONE_LEAD
            and volunteer.zone_id != request.user.zone_id
        ):
            raise PermissionDenied

        messages.success(request, "Volunteer added.")
        return redirect("volunteers")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": "Add volunteer",
        },
    )


@login_required
def volunteer_edit(request, pk):
    volunteer = get_object_or_404(
        User,
        pk=pk,
        role=User.Role.VOLUNTEER,
    )

    if not has_role(request.user, *MANAGERS) or (
        request.user.role == User.Role.ZONE_LEAD
        and volunteer.zone_id != request.user.zone_id
    ):
        raise PermissionDenied

    form = VolunteerForm(
        request.POST or None,
        instance=volunteer,
    )

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        form.fields["zone"].queryset = Zone.objects.filter(
            pk=request.user.zone_id
        )

    if request.method == "POST" and form.is_valid():
        form.save()

        messages.success(request, "Volunteer updated.")
        return redirect("volunteers")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": "Edit volunteer",
        },
    )


# ADMINISTRATOR: ROLE MANAGEMENT

@login_required
def role_management(request):
    if not is_administrator(request.user):
        raise PermissionDenied

    users = (
        User.objects.select_related("zone")
        .order_by("role", "username")
    )

    users = users.exclude(is_superuser=True)

    return render(
        request,
        "volunteering/role_management.html",
        {"users": users},
    )


@login_required
def user_role_edit(request, pk):
    if not is_administrator(request.user):
        raise PermissionDenied

    target_user = get_object_or_404(User, pk=pk)

    if target_user.is_superuser:
        raise PermissionDenied

    if target_user.pk == request.user.pk:
        messages.error(
            request,
            "You cannot change your own role.",
        )
        return redirect("role-management")

    form = UserRoleForm(
        request.POST or None,
        instance=target_user,
    )

    if request.method == "POST" and form.is_valid():
        form.save()

        messages.success(
            request,
            f"Role updated for {target_user.username}.",
        )

        return redirect("role-management")

    return render(
        request,
        "volunteering/form_page.html",
        {
            "form": form,
            "title": f"Change role: {target_user.username}",
        },
    )


@login_required
def assignment_list(request):
    return render(
        request,
        "volunteering/assignments.html",
        {
            "assignments": _visible_assignments(request.user),
            "can_review": has_role(
                request.user,
                *MANAGERS,
            ),
        },
    )


@login_required
@require_POST
def assignment_request(request):
    form = AssignmentRequestForm(
        request.POST,
        user=request.user,
    )

    if form.is_valid():
        shift = form.cleaned_data["shift"]

        volunteer = (
            request.user
            if request.user.role == User.Role.VOLUNTEER
            else form.cleaned_data.get("volunteer")
        )

        allowed = volunteer is not None and (
            request.user.role == User.Role.VOLUNTEER
            or (
                has_role(request.user, *MANAGERS)
                and (
                    request.user.role != User.Role.ZONE_LEAD
                    or volunteer.zone_id == request.user.zone_id
                )
            )
        )

        zone_access = (
            request.user.role == User.Role.VOLUNTEER
            or can_manage_zone(
                request.user,
                shift.event.zone_id,
            )
        )

        if allowed and zone_access:
            try:
                request_assignment(
                    request.user,
                    volunteer,
                    shift,
                )

                messages.success(
                    request,
                    "Assignment request submitted for approval.",
                )

            except ValidationError as exc:
                messages.error(request, exc.messages[0])

        else:
            raise PermissionDenied

    else:
        messages.error(
            request,
            "Choose a valid volunteer and shift.",
        )

    return redirect("shifts")


@login_required
@require_POST
def assignment_action(request, pk, action):
    assignment = get_object_or_404(
        Assignment.objects.select_related(
            "volunteer",
            "shift__event__zone",
        ),
        pk=pk,
    )

    if action == "withdraw":
        allowed = (
            assignment.volunteer_id == request.user.pk
            or (
                has_role(request.user, *MANAGERS)
                and can_manage_zone(
                    request.user,
                    assignment.shift.event.zone_id,
                )
            )
        )
    else:
        allowed = (
            has_role(request.user, *MANAGERS)
            and can_manage_zone(
                request.user,
                assignment.shift.event.zone_id,
            )
        )

    if not allowed:
        raise PermissionDenied

    try:
        transition_assignment(
            request.user,
            assignment.pk,
            action,
        )

        messages.success(
            request,
            f"Assignment {action}d.",
        )

    except ValidationError as exc:
        messages.error(request, exc.messages[0])

    return redirect("assignments")


@login_required
def audit_history(request):
    logs = AuditLog.objects.select_related(
        "actor",
        "assignment",
        "shift",
    )

    if request.user.role == User.Role.ZONE_LEAD and not request.user.is_superuser:
        logs = logs.filter(
            shift__event__zone=request.user.zone
        )

    elif request.user.role == User.Role.VOLUNTEER and not request.user.is_superuser:
        logs = logs.filter(
            Q(assignment__volunteer=request.user)
            | Q(actor=request.user)
        )

    return render(
        request,
        "volunteering/audit.html",
        {"logs": logs[:200]},
    )
