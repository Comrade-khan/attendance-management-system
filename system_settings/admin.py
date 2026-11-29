from django.contrib import admin
from .models import SystemSetting


@admin.register(SystemSetting)
class SystemSettingAdmin(admin.ModelAdmin):

    list_display = (
        'attendance_threshold',
        'late_attendance_credit',
        'teachers_can_mark_attendance',
        'offline_sync_expiry_days',
        'students_can_export_reports',
        'updated_at',
    )

    fieldsets = (
        ('Attendance Rules', {
            'fields': (
                'attendance_threshold',
                'late_attendance_credit',
            ),
        }),
        ('Teacher Permissions', {
            'fields': ('teachers_can_mark_attendance',),
        }),
        ('Offline Synchronization', {
            'fields': ('offline_sync_expiry_days',),
        }),
        ('Student Permissions', {
            'fields': ('students_can_export_reports',),
        }),
    )

    def has_add_permission(self, request):
        return not SystemSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False