
from django.contrib import admin
from .models import AttendanceSession, AttendanceRecord
from django.core.exceptions import PermissionDenied, ValidationError
from accounts.models import User
from .models import AttendanceCorrectionRequest

from .services import (
    approve_attendance_correction_request,
    reject_attendance_correction_request,
)
class AttendanceRecordInline(admin.TabularInline):
    model = AttendanceRecord
    extra = 0
    readonly_fields = ('marked_at',)



@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'timetable',
        'date',
        'created_by',
        'is_submitted',
        'submitted_at',
        'created_at',
    )

    list_filter = (
        'date',
        'timetable__day',
        'is_submitted',
    )

    search_fields = (
        'timetable__semester_subject__subject__name',
        'created_by__user__username',
    )

    readonly_fields = (
        'created_at',
        'updated_at',
        'submitted_at',
    )

    inlines = [AttendanceRecordInline]



@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('student', 'session', 'status', 'marked_at')
    list_filter = ('status', 'session__date')
    search_fields = (
        'student__roll_number',
        'student__user__username',
    )
    readonly_fields = ('marked_at',)

@admin.register(AttendanceCorrectionRequest)
class AttendanceCorrectionRequestAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'student_name',
        'subject_name',
        'current_status',
        'requested_status',
        'status',
        'requested_by',
        'created_at',
        'reviewed_by',
        'reviewed_at',
    )

    list_filter = (
        'status',
        'created_at',
    )

    search_fields = (
        'record__student__roll_number',
        'record__student__user__first_name',
        'record__student__user__last_name',
        'record__session__timetable__semester_subject__subject__name',
        'requested_by__user__username',
    )

    actions = [
        'approve_requests',
        'reject_requests',
    ]

    def student_name(self, obj):
        return obj.record.student.user.get_full_name() or (
            obj.record.student.user.username
        )

    student_name.short_description = 'Student'

    def subject_name(self, obj):
        return (
            obj.record.session.timetable
            .semester_subject.subject.name
        )

    subject_name.short_description = 'Subject'

    def get_readonly_fields(self, request, obj=None):
        return [
            field.name
            for field in self.model._meta.fields
        ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return (
            request.user.is_superuser
            or request.user.role == User.Role.ADMINISTRATOR
        )

    @admin.action(description='Approve selected correction requests')
    def approve_requests(self, request, queryset):

        if not (
            request.user.is_superuser
            or request.user.role == User.Role.ADMINISTRATOR
        ):
            self.message_user(
                request,
                'Only administrators can approve requests.',
                level='error'
            )
            return

        approved_count = 0
        error_count = 0

        for correction in queryset:

            try:
                approve_attendance_correction_request(
                    correction.pk,
                    request.user
                )

                approved_count += 1

            except (ValidationError, PermissionDenied) as error:

                error_count += 1

                self.message_user(
                    request,
                    f'Request #{correction.pk}: {error}',
                    level='error'
                )

        if approved_count:
            self.message_user(
                request,
                f'{approved_count} correction request(s) approved.'
            )

        if error_count:
            self.message_user(
                request,
                f'{error_count} request(s) could not be approved.',
                level='error'
            )

    @admin.action(description='Reject selected correction requests')
    def reject_requests(self, request, queryset):

        if not (
            request.user.is_superuser
            or request.user.role == User.Role.ADMINISTRATOR
        ):
            self.message_user(
                request,
                'Only administrators can reject requests.',
                level='error'
            )
            return

        rejected_count = 0
        error_count = 0

        for correction in queryset:

            try:
                reject_attendance_correction_request(
                    correction.pk,
                    request.user
                )

                rejected_count += 1

            except (ValidationError, PermissionDenied) as error:

                error_count += 1

                self.message_user(
                    request,
                    f'Request #{correction.pk}: {error}',
                    level='error'
                )

        if rejected_count:
            self.message_user(
                request,
                f'{rejected_count} correction request(s) rejected.'
            )

        if error_count:
            self.message_user(
                request,
                f'{error_count} request(s) could not be rejected.',
                level='error'
            )
