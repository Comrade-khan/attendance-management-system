
from django.contrib import admin
from .models import (
    Department,
    AcademicSession,
    Semester,
    Subject,
    SemesterSubject,
    Timetable,
)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'is_active', 'created_at')
    search_fields = ('name', 'code')
    list_filter = ('is_active',)


@admin.register(AcademicSession)
class AcademicSessionAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'department',
        'start_date',
        'end_date',
        'is_active',
    )
    search_fields = ('name', 'department__name')
    list_filter = ('department', 'is_active')


class SemesterSubjectInline(admin.TabularInline):
    model = SemesterSubject
    extra = 1


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'academic_session',
        'start_date',
        'end_date',
        'is_active',
    )
    search_fields = ('name', 'academic_session__name')
    list_filter = ('academic_session', 'is_active')
    inlines = [SemesterSubjectInline]


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'code',
        'department',
        'credit_hours',
        'is_active',
    )
    search_fields = ('name', 'code')
    list_filter = ('department', 'is_active')


@admin.register(SemesterSubject)
class SemesterSubjectAdmin(admin.ModelAdmin):
    list_display = ('semester', 'subject', 'is_active')
    search_fields = ('semester__name', 'subject__name')
    list_filter = ('is_active',)

@admin.register(Timetable)
class TimetableAdmin(admin.ModelAdmin):

    list_display = (
        'semester_subject',
        'teacher',
        'day',
        'start_time',
        'end_time',
        'classroom',
        'is_active',
    )

    list_filter = (
        'day',
        'is_active',
        'semester_subject__semester',
        'teacher',
    )

    search_fields = (
        'semester_subject__subject__name',
        'semester_subject__subject__code',
        'teacher__user__first_name',
        'teacher__user__last_name',
        'classroom',
    )

    ordering = (
        'day',
        'start_time',
    )
