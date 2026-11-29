
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.http import HttpResponseRedirect
from django.contrib.auth.admin import UserAdmin
from django.db import transaction
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from .models import StudentSemesterHistory
from .promotion_forms import (
    StudentPromotionForm,
    BulkStudentPromotionForm,
)
from .services import promote_student
from django.contrib.admin import SimpleListFilter

from .models import (
    User,
    StudentProfile,
    TeacherProfile,
    StudentEnrollment,
    TeacherSubject,
    StudentSemesterHistory,
)
from .forms import StudentCreationForm, TeacherCreationForm


@admin.register(User)
class CustomUserAdmin(UserAdmin):

    fieldsets = UserAdmin.fieldsets + (
        ('Attendance System', {
            'fields': ('role',)
        }),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Attendance System', {
            'fields': ('role',)
        }),
    )

    def get_urls(self):
        custom_urls = [
            path(
                'add-student/',
                self.admin_site.admin_view(self.add_student_view),
                name='accounts_user_add_student',
            ),
            path(
                'add-teacher/',
                self.admin_site.admin_view(self.add_teacher_view),
                name='accounts_user_add_teacher',
            ),
        ]
        return custom_urls + super().get_urls()

    def add_student_view(self, request):
        return self.create_account_view(
            request,
            StudentCreationForm,
            'Create Student Account',
        )

    def add_teacher_view(self, request):
        return self.create_account_view(
            request,
            TeacherCreationForm,
            'Create Teacher Account',
        )

    def create_account_view(self, request, form_class, title):
        if request.method == 'POST':
            form = form_class(request.POST)

            if form.is_valid():
                with transaction.atomic():
                    form.save()

                messages.success(
                    request,
                    'Account and profile created successfully.'
                )
                return redirect(
                    reverse('admin:accounts_user_changelist')
                )
        else:
            form = form_class()

        context = {
            **self.admin_site.each_context(request),
            'title': title,
            'form': form,
            'opts': self.model._meta,
        }

        return TemplateResponse(
            request,
            'admin/accounts/user/create_account.html',
            context,
        )
    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}

        extra_context['add_student_url'] = reverse(
            'admin:accounts_user_add_student'
        )
        extra_context['add_teacher_url'] = reverse(
            'admin:accounts_user_add_teacher'
        )

        return super().changelist_view(
            request,
            extra_context=extra_context
        )

class StudentAccountStatusFilter(SimpleListFilter):
    title = 'Account Status'
    parameter_name = 'account_status'

    def lookups(self, request, model_admin):
        return (
            ('active', 'Active Students'),
            ('inactive', 'Deactivated Students'),
            ('all', 'All Students'),
        )

    def choices(self, changelist):
        for lookup, title in self.lookup_choices:
            yield {
                'selected': (
                    self.value() == lookup
                    or (
                        self.value() is None
                        and lookup == 'active'
                    )
                ),
                'query_string': changelist.get_query_string(
                    {self.parameter_name: lookup},
                    [],
                ),
                'display': title,
            }

    def queryset(self, request, queryset):
        status = self.value() or 'active'

        if status == 'active':
            return queryset.filter(user__is_active=True)

        if status == 'inactive':
            return queryset.filter(user__is_active=False)

        if status == 'all':
            return queryset

        return queryset.filter(user__is_active=True)
@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    actions = [
    'deactivate_students',
    'reactivate_students',
    'bulk_promote_students',
]

    list_display = (
        'roll_number',
        'registration_number',
        'user',
        'department',
        'semester',
        'account_status',
        'promote_button',
    )

    search_fields = (
        'roll_number',
        'registration_number',
        'user__first_name',
        'user__last_name',
    )

    list_filter = (
    StudentAccountStatusFilter,
    'department',
    'semester',
    )

    def get_urls(self):
        custom_urls = [
            path(
                '<int:student_id>/promote/',
                self.admin_site.admin_view(self.promote_student_view),
                name='accounts_studentprofile_promote',
            ),
        ]

        return custom_urls + super().get_urls()

    @admin.display(description='Promotion')
    def promote_button(self, obj):
        url = reverse(
            'admin:accounts_studentprofile_promote',
            args=[obj.pk],
        )

        return format_html(
            '<a class="button" href="{}">Promote</a>',
            url,
        )
    @admin.display(
        description='Account Status',
        ordering='user__is_active',
    )
    def account_status(self, obj):
        if obj.user.is_active:
            return 'Active'

        return 'Deactivated'

    @admin.action(
        description='Deactivate selected students (preserve records)'
    )
    def deactivate_students(self, request, queryset):

        students = queryset.filter(
            user__is_active=True
        ).select_related('user')

        count = 0

        with transaction.atomic():
            for student in students:
                student.user.is_active = False
                student.user.save(update_fields=['is_active'])
                count += 1

        if count:
            messages.success(
                request,
                f'{count} student account(s) deactivated. '
                'Academic and attendance records have been preserved.'
            )
        else:
            messages.info(
                request,
                'No active student accounts were selected.'
            )

    @admin.action(
        description='Reactivate selected student accounts'
    )
    def reactivate_students(self, request, queryset):

        students = queryset.filter(
            user__is_active=False
        ).select_related('user')

        count = 0

        with transaction.atomic():
            for student in students:
                student.user.is_active = True
                student.user.save(update_fields=['is_active'])
                count += 1

        if count:
            messages.success(
                request,
                f'{count} student account(s) reactivated successfully.'
            )
        else:
            messages.info(
                request,
                'No deactivated student accounts were selected.'
            )
    def promote_student_view(self, request, student_id):

        student = self.get_object(request, student_id)

        if student is None:
            messages.error(request, 'Student not found.')
            return HttpResponseRedirect(
                reverse('admin:accounts_studentprofile_changelist')
            )

        if request.method == 'POST':
            form = StudentPromotionForm(
                request.POST,
                student=student,
            )

            if form.is_valid():
                try:
                    promote_student(
                        student_id=student.pk,
                        destination_semester_id=(
                            form.cleaned_data['destination_semester'].pk
                        ),
                    )

                    messages.success(
                        request,
                        f'{student.roll_number} was promoted successfully.'
                    )

                    return HttpResponseRedirect(
                        reverse('admin:accounts_studentprofile_changelist')
                    )

                except ValidationError as error:
                    form.add_error(None, error)

        else:
            form = StudentPromotionForm(student=student)

        context = {
            **self.admin_site.each_context(request),
            'title': 'Promote Student',
            'student': student,
            'form': form,
            'opts': self.model._meta,
            'cancel_url': reverse(
                'admin:accounts_studentprofile_changelist'
            ),
        }

        return TemplateResponse(
            request,
            'admin/accounts/studentprofile/promote_student.html',
            context,
        )
    
    @admin.action(description='Promote selected students to another semester')
    def bulk_promote_students(self, request, queryset):

        students = list(queryset.select_related(
            'department',
            'semester',
            'user',
        ))

        if not students:
            messages.error(request, 'No students were selected.')
            return None

        department_ids = {
            student.department_id for student in students
        }

        if len(department_ids) != 1:
            messages.error(
                request,
                'Please select students from the same department only.'
            )
            return None

        department = students[0].department

        if request.POST.get('confirm_bulk_promotion') == '1':

            form = BulkStudentPromotionForm(
                request.POST,
                department=department,
            )

            if form.is_valid():
                destination = form.cleaned_data['destination_semester']

                try:
                    with transaction.atomic():
                        for student in students:
                            promote_student(
                                student_id=student.pk,
                                destination_semester_id=destination.pk,
                            )

                    messages.success(
                        request,
                        f'{len(students)} students were promoted successfully.'
                    )

                    return redirect(
                        'admin:accounts_studentprofile_changelist'
                    )

                except ValidationError as error:
                    messages.error(request, str(error))

        else:
            form = BulkStudentPromotionForm(
                department=department,
            )

        context = {
            **self.admin_site.each_context(request),
            'title': 'Bulk Student Promotion',
            'students': students,
            'form': form,
            'opts': self.model._meta,
            'cancel_url': reverse(
                'admin:accounts_studentprofile_changelist'
            ),
        }

        return TemplateResponse(
            request,
            'admin/accounts/studentprofile/bulk_promote_students.html',
            context,
        )


@admin.register(TeacherProfile)
class TeacherProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'department',
        'is_attendance_enabled',
    )
    search_fields = (
        'user__first_name',
        'user__last_name',
        'user__username',
    )
    list_filter = ('department', 'is_attendance_enabled')


@admin.register(StudentEnrollment)
class StudentEnrollmentAdmin(admin.ModelAdmin):
    list_display = (
        'student',
        'semester_subject',
        'is_active',
        'enrolled_at',
    )
    search_fields = (
        'student__roll_number',
        'student__registration_number',
        'student__user__first_name',
        'student__user__last_name',
        'semester_subject__subject__name',
        'semester_subject__subject__code',
    )
    list_filter = (
        'is_active',
        'semester_subject__semester',
    )


@admin.register(TeacherSubject)
class TeacherSubjectAdmin(admin.ModelAdmin):
    list_display = (
        'teacher',
        'semester_subject',
        'is_active',
        'assigned_at',
    )
    search_fields = (
        'teacher__user__first_name',
        'teacher__user__last_name',
        'teacher__user__username',
        'semester_subject__subject__name',
        'semester_subject__subject__code',
    )
    list_filter = (
        'is_active',
        'semester_subject__semester',
    )
@admin.register(StudentSemesterHistory)
class StudentSemesterHistoryAdmin(admin.ModelAdmin):

    list_display = (
        'student',
        'get_student_name',
        'get_department',
        'semester',
        'enrolled_on',
        'completed_on',
        'status',
    )

    search_fields = (
        'student__roll_number',
        'student__registration_number',
        'student__user__first_name',
        'student__user__last_name',
    )

    list_filter = (
        'status',
        'semester',
        'student__department',
    )

    ordering = (
        'student__roll_number',
        'semester__start_date',
    )

    @admin.display(description='Student Name')
    def get_student_name(self, obj):
        return obj.student.user.get_full_name()

    @admin.display(description='Department')
    def get_department(self, obj):
        return obj.student.department

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False