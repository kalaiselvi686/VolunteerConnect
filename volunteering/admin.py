from django.contrib import admin

# Register your models here.
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Assignment, AuditLog, Event, SchedulingMutex, Shift, User, Zone


@admin.register(User)
class VolunteerConnectUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("VolunteerConnect", {"fields": ("role", "phone", "zone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("VolunteerConnect", {"fields": ("role", "phone", "zone")}),)
    list_display = ("username", "email", "role", "zone", "is_staff")
    list_filter = ("role", "zone", "is_staff")


admin.site.register(Zone)
admin.site.register(Event)
admin.site.register(Shift)
@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ("volunteer", "shift", "status", "requested_at", "reviewed_by")
    list_filter = ("status", "shift__event")
    readonly_fields = ("volunteer", "shift", "status", "requested_at", "updated_at", "reviewed_by", "reviewed_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "result")
    list_filter = ("action", "result")
    readonly_fields = ("actor", "assignment", "shift", "action", "old_state", "new_state", "result", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(SchedulingMutex)
