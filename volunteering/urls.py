from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("dashboard/data/", views.dashboard_data, name="dashboard-data"),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=LoginForm,
        ),
        name="login",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/register/", views.register, name="register"),
    path("events/", views.event_list, name="events"),
    path("events/new/", views.event_create, name="event-create"),
    path("events/<int:pk>/edit/", views.event_edit, name="event-edit"),
    path("events/<int:pk>/delete/", views.event_delete, name="event-delete"),
    path("shifts/", views.shift_list, name="shifts"),
    path("shifts/new/", views.shift_create, name="shift-create"),
    path("shifts/<int:pk>/edit/", views.shift_edit, name="shift-edit"),
    path("volunteers/", views.volunteer_list, name="volunteers"),
    path("volunteers/new/", views.volunteer_create, name="volunteer-create"),
    path("volunteers/<int:pk>/edit/", views.volunteer_edit, name="volunteer-edit"),
    path("assignments/", views.assignment_list, name="assignments"),
    path("assignments/request/", views.assignment_request, name="assignment-request"),
    path("assignments/<int:pk>/<str:action>/", views.assignment_action, name="assignment-action"),
    path("audit/", views.audit_history, name="audit"),
    path("roles/", views.role_management, name="role-management"),
    path("roles/<int:pk>/edit/", views.user_role_edit, name="user-role-edit"),
]
