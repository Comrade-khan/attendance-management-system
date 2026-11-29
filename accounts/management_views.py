from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.contrib.auth.forms import SetPasswordForm

from .management_forms import (
    ManagementStudentCreationForm,
    ManagementTeacherCreationForm,
    StudentProfileUpdateForm,
    TeacherProfileUpdateForm,
    StudentEnrollmentManagementForm,
    TeacherSubjectManagementForm,
)
from .models import (
    User,
    StudentProfile,
    TeacherProfile,
    StudentEnrollment,
    TeacherSubject,
    StudentSemesterHistory,
)


def administrator_required(view_func):
    """Allow only authenticated administrators and Django superusers."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_superuser or request.user.role == User.Role.ADMINISTRATOR):
            return HttpResponseForbidden('You are not authorized to access User Management.')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _base_context(title, active=''):
    return {
        'page_title': title,
        'active_section': active,
    }


def _render_list(request, *, title, description, columns, rows, active, add_url=None, add_label=None, extra_url=None, extra_label=None, extra_context=None):
    context = _base_context(title, active)
    context.update(extra_context or {})
    context.update({
        'description': description,
        'columns': columns,
        'rows': rows,
        'add_url': add_url,
        'add_label': add_label,
        'extra_url': extra_url,
        'extra_label': extra_label,
        'query': request.GET.get('q', '').strip(),
    })
    return render(request, 'accounts/management/list.html', context)


def _filtered(queryset, request, fields):
    query = request.GET.get('q', '').strip()
    if query:
        from django.db.models import Q
        condition = Q()
        for field in fields:
            condition |= Q(**{f'{field}__icontains': query})
        queryset = queryset.filter(condition)
    return queryset


@administrator_required
def management_home(request):
    context = _base_context('User Management', 'home')
    context.update({
        'user_count': User.objects.count(),
        'student_count': StudentProfile.objects.count(),
        'teacher_count': TeacherProfile.objects.count(),
        'active_students': StudentProfile.objects.filter(user__is_active=True).count(),
        'active_teachers': TeacherProfile.objects.filter(user__is_active=True).count(),
        'enrollment_count': StudentEnrollment.objects.filter(is_active=True).count(),
        'assignment_count': TeacherSubject.objects.filter(is_active=True).count(),
        'sections': [
            {'title': 'User Accounts', 'description': 'Review accounts, roles and account activation.', 'url': 'accounts:user_management:user_accounts', 'icon': '♙'},
            {'title': 'Student Profiles', 'description': 'Manage student identity and academic profile details.', 'url': 'accounts:user_management:students', 'icon': '▤'},
            {'title': 'Teacher Profiles', 'description': 'Manage teacher details and attendance permission.', 'url': 'accounts:user_management:teachers', 'icon': '♧'},
            {'title': 'Student Enrollments', 'description': 'Manage students enrolled in semester subject offerings.', 'url': 'accounts:user_management:enrollments', 'icon': '✓'},
            {'title': 'Teacher Subject Assignments', 'description': 'Assign teachers to the correct semester subject offerings.', 'url': 'accounts:user_management:teacher_assignments', 'icon': '▥'},
            {'title': 'Student Semester History', 'description': 'Review current, completed and withdrawn semester history.', 'url': 'accounts:user_management:semester_history', 'icon': '◷'},
        ],
    })
    return render(request, 'accounts/management/home.html', context)


@administrator_required
def user_accounts(request):
    users = User.objects.all().order_by('role', 'username')
    users = _filtered(users, request, ['username', 'first_name', 'last_name', 'email'])
    role = request.GET.get('role', '').strip()
    if role in User.Role.values:
        users = users.filter(role=role)
    status = request.GET.get('status', '').strip()
    if status == 'active':
        users = users.filter(is_active=True)
    elif status == 'inactive':
        users = users.filter(is_active=False)

    rows = []
    for user in users:
        can_toggle = not user.is_superuser and user.role != User.Role.ADMINISTRATOR and user.pk != request.user.pk
        can_reset_password = (
            not user.is_superuser
            and user.role in [User.Role.STUDENT, User.Role.TEACHER]
        )

        rows.append({
            'cells': [
                user.username,
                user.get_full_name() or '—',
                user.get_role_display(),
                user.email or '—',
            ],
            'status': 'Active' if user.is_active else 'Deactivated',
            'status_class': 'active' if user.is_active else 'inactive',
            'toggle_url': (
                f'/accounts/management/users/{user.pk}/toggle/'
                if can_toggle else None
            ),
            'toggle_label': 'Deactivate' if user.is_active else 'Reactivate',
            'toggle_confirm': (
                'Change this account status? Existing academic '
                'and attendance records will be preserved.'
            ),
            'reset_password_url': (
                f'/accounts/management/users/{user.pk}/reset-password/'
                if can_reset_password else None
            ),
        })
    return _render_list(
        request, title='User Accounts', description='Review user accounts, roles and login status. Roles are fixed by the account creation workflow to protect profile consistency.',
        columns=['Username', 'Full Name', 'Role', 'Email'], rows=rows, active='accounts',
        add_url=None, add_label=None,
        extra_context={
            'role_choices': User.Role.choices,
            'selected_role': role,
            'selected_status': status,
        },
    )


@administrator_required
def student_list(request):
    students = StudentProfile.objects.select_related('user', 'department', 'semester__academic_session').order_by('roll_number')
    students = _filtered(students, request, ['roll_number', 'registration_number', 'user__username', 'user__first_name', 'user__last_name'])
    rows = []
    for student in students:
        rows.append({
            'cells': [student.roll_number, student.registration_number, student.user.get_full_name() or student.user.username, student.department.code, f'{student.semester.academic_session.name} — {student.semester.name}'],
            'status': 'Active' if student.user.is_active else 'Deactivated',
            'status_class': 'active' if student.user.is_active else 'inactive',
            'edit_url': f'/accounts/management/students/{student.pk}/edit/',
            'toggle_url': f'/accounts/management/users/{student.user_id}/toggle/?return_to=students' if not student.user.is_superuser else None,
            'toggle_label': 'Deactivate' if student.user.is_active else 'Reactivate',
            'toggle_confirm': 'Change this student account status? Attendance and academic history will be preserved.',
        })
    return _render_list(
        request, title='Student Profiles', description='Manage student identity details and account status. Semester changes must use the existing student promotion workflow.',
        columns=['Roll Number', 'Registration Number', 'Student Name', 'Department', 'Current Semester'], rows=rows, active='students',
        add_url='/accounts/management/students/add/', add_label='Add Student',
        extra_url='/admin/accounts/studentprofile/', extra_label='Open Promotion Tools',
    )


@administrator_required
def student_create(request):
    if request.method == 'POST':
        form = ManagementStudentCreationForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                messages.success(request, 'Student account, profile and current semester history were created successfully.')
                return redirect('accounts:user_management:students')
            except IntegrityError:
                form.add_error(None, 'A user, roll number or registration number already exists. Please review the entered details.')
    else:
        form = ManagementStudentCreationForm()
    context = _base_context('Create Student Account', 'students')
    context.update({'form': form, 'form_description': 'Create the login account and student profile together. A current semester history record will also be created.'})
    return render(request, 'accounts/management/form.html', context)


@administrator_required
def student_edit(request, student_id):
    student = get_object_or_404(StudentProfile.objects.select_related('user', 'department', 'semester'), pk=student_id)
    if request.method == 'POST':
        form = StudentProfileUpdateForm(request.POST, student=student)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                messages.success(request, 'Student profile updated. The current semester and semester history were left unchanged.')
                return redirect('accounts:user_management:students')
            except IntegrityError:
                form.add_error(None, 'The roll number or registration number is already in use.')
    else:
        form = StudentProfileUpdateForm(student=student)
    context = _base_context('Edit Student Profile', 'students')
    context.update({
        'form': form,
        'form_description': 'Update identity details only. Department and semester are displayed for reference; use the established promotion workflow for semester changes.',
        'readonly_details': [
            ('Department', student.department.name),
            ('Current semester', str(student.semester)),
            ('Account status', 'Active' if student.user.is_active else 'Deactivated'),
        ],
    })
    return render(request, 'accounts/management/form.html', context)


@administrator_required
def teacher_list(request):
    teachers = TeacherProfile.objects.select_related('user', 'department').order_by('user__first_name', 'user__last_name')
    teachers = _filtered(teachers, request, ['user__username', 'user__first_name', 'user__last_name', 'user__email', 'department__name'])
    rows = []
    for teacher in teachers:
        rows.append({
            'cells': [teacher.user.get_full_name() or teacher.user.username, teacher.user.email or '—', teacher.department.name, 'Enabled' if teacher.is_attendance_enabled else 'Disabled'],
            'status': 'Active' if teacher.user.is_active else 'Deactivated',
            'status_class': 'active' if teacher.user.is_active else 'inactive',
            'edit_url': f'/accounts/management/teachers/{teacher.pk}/edit/',
            'toggle_url': f'/accounts/management/users/{teacher.user_id}/toggle/?return_to=teachers' if not teacher.user.is_superuser else None,
            'toggle_label': 'Deactivate' if teacher.user.is_active else 'Reactivate',
            'toggle_confirm': 'Change this teacher account status? Existing timetable and attendance history will be preserved.',
        })
    return _render_list(
        request, title='Teacher Profiles', description='Manage teacher details and their independent attendance-marking permission.',
        columns=['Teacher Name', 'Email', 'Department', 'Attendance Permission'], rows=rows, active='teachers',
        add_url='/accounts/management/teachers/add/', add_label='Add Teacher',
    )


@administrator_required
def teacher_create(request):
    if request.method == 'POST':
        form = ManagementTeacherCreationForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                messages.success(request, 'Teacher account and profile were created successfully.')
                return redirect('accounts:user_management:teachers')
            except IntegrityError:
                form.add_error(None, 'This username is already in use. Please choose another username.')
    else:
        form = ManagementTeacherCreationForm()
    context = _base_context('Create Teacher Account', 'teachers')
    context.update({'form': form, 'form_description': 'Create the login account and teacher profile together.'})
    return render(request, 'accounts/management/form.html', context)


@administrator_required
def teacher_edit(request, teacher_id):
    teacher = get_object_or_404(TeacherProfile.objects.select_related('user', 'department'), pk=teacher_id)
    if request.method == 'POST':
        form = TeacherProfileUpdateForm(request.POST, teacher=teacher)
        if form.is_valid():
            with transaction.atomic():
                form.save()
            messages.success(request, 'Teacher profile and attendance-marking permission updated.')
            return redirect('accounts:user_management:teachers')
    else:
        form = TeacherProfileUpdateForm(teacher=teacher)
    context = _base_context('Edit Teacher Profile', 'teachers')
    context.update({
        'form': form,
        'form_description': 'Update teacher contact details and attendance-marking permission. Department is kept fixed to protect existing subject assignments and timetable relationships.',
        'readonly_details': [('Department', teacher.department.name), ('Username', teacher.user.username)],
    })
    return render(request, 'accounts/management/form.html', context)


@administrator_required
def enrollment_list(request):
    enrollments = StudentEnrollment.objects.select_related(
        'student__user', 'student__semester', 'semester_subject__subject',
        'semester_subject__semester__academic_session'
    ).order_by('student__roll_number', 'semester_subject__subject__name')
    enrollments = _filtered(enrollments, request, [
        'student__roll_number', 'student__registration_number', 'student__user__first_name',
        'student__user__last_name', 'semester_subject__subject__name', 'semester_subject__subject__code'
    ])
    rows = []
    for enrollment in enrollments:
        offering = enrollment.semester_subject
        rows.append({
            'cells': [enrollment.student.roll_number, enrollment.student.user.get_full_name() or enrollment.student.user.username, offering.subject.name, f'{offering.semester.academic_session.name} — {offering.semester.name}'],
            'status': 'Active' if enrollment.is_active else 'Inactive',
            'status_class': 'active' if enrollment.is_active else 'inactive',
            'edit_url': f'/accounts/management/enrollments/{enrollment.pk}/edit/' if (enrollment.is_active and enrollment.student.user.is_active and enrollment.semester_subject.is_active and enrollment.semester_subject.semester.is_active and enrollment.semester_subject.subject.is_active) else None,
            'toggle_url': f'/accounts/management/enrollments/{enrollment.pk}/toggle/',
            'toggle_label': 'Deactivate' if enrollment.is_active else 'Reactivate',
            'toggle_confirm': 'Change this enrollment status? The enrollment record will not be deleted.',
        })
    return _render_list(request, title='Student Enrollments', description='Manage students enrolled in semester subject offerings. The form enforces the student’s current-semester rule.', columns=['Roll Number', 'Student', 'Subject', 'Semester'], rows=rows, active='enrollments', add_url='/accounts/management/enrollments/add/', add_label='Add Enrollment')


@administrator_required
def enrollment_form(request, enrollment_id=None):
    instance = get_object_or_404(StudentEnrollment, pk=enrollment_id) if enrollment_id else None
    if request.method == 'POST':
        form = StudentEnrollmentManagementForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                messages.success(request, 'Student enrollment saved successfully.')
                return redirect('accounts:user_management:enrollments')
            except (IntegrityError, ValidationError):
                form.add_error(None, 'This enrollment already exists or violates the student’s semester rules.')
    else:
        form = StudentEnrollmentManagementForm(instance=instance, initial={'is_active': True} if instance is None else None)
    context = _base_context('Edit Student Enrollment' if instance else 'Create Student Enrollment', 'enrollments')
    context.update({'form': form, 'form_description': 'A student can only be enrolled in subject offerings belonging to their currently assigned semester.'})
    return render(request, 'accounts/management/form.html', context)


@administrator_required
def teacher_assignment_list(request):
    assignments = TeacherSubject.objects.select_related(
        'teacher__user', 'teacher__department', 'semester_subject__subject',
        'semester_subject__semester__academic_session'
    ).order_by('teacher__user__first_name', 'semester_subject__subject__name')
    assignments = _filtered(assignments, request, [
        'teacher__user__first_name', 'teacher__user__last_name', 'teacher__user__username',
        'semester_subject__subject__name', 'semester_subject__subject__code'
    ])
    rows = []
    for assignment in assignments:
        offering = assignment.semester_subject
        rows.append({
            'cells': [assignment.teacher.user.get_full_name() or assignment.teacher.user.username, assignment.teacher.department.name, offering.subject.name, f'{offering.semester.academic_session.name} — {offering.semester.name}'],
            'status': 'Active' if assignment.is_active else 'Inactive',
            'status_class': 'active' if assignment.is_active else 'inactive',
            'edit_url': f'/accounts/management/teacher-assignments/{assignment.pk}/edit/' if (assignment.is_active and assignment.teacher.user.is_active and assignment.semester_subject.is_active and assignment.semester_subject.semester.is_active and assignment.semester_subject.subject.is_active) else None,
            'toggle_url': f'/accounts/management/teacher-assignments/{assignment.pk}/toggle/',
            'toggle_label': 'Deactivate' if assignment.is_active else 'Reactivate',
            'toggle_confirm': 'Change this teacher-subject assignment status? Timetable and attendance history will be preserved.',
        })
    return _render_list(request, title='Teacher Subject Assignments', description='Assign teachers only to subject offerings in their own department.', columns=['Teacher', 'Department', 'Subject', 'Semester'], rows=rows, active='assignments', add_url='/accounts/management/teacher-assignments/add/', add_label='Assign Subject')


@administrator_required
def teacher_assignment_form(request, assignment_id=None):
    instance = get_object_or_404(TeacherSubject, pk=assignment_id) if assignment_id else None
    if request.method == 'POST':
        form = TeacherSubjectManagementForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                messages.success(request, 'Teacher subject assignment saved successfully.')
                return redirect('accounts:user_management:teacher_assignments')
            except IntegrityError:
                form.add_error(None, 'This teacher is already assigned to that subject offering.')
    else:
        form = TeacherSubjectManagementForm(instance=instance, initial={'is_active': True} if instance is None else None)
    context = _base_context('Edit Teacher Assignment' if instance else 'Assign Subject to Teacher', 'assignments')
    context.update({'form': form, 'form_description': 'The teacher and subject offering must belong to the same department. Duplicate assignments are prevented.'})
    return render(request, 'accounts/management/form.html', context)


@administrator_required
def semester_history_list(request):
    history = StudentSemesterHistory.objects.select_related(
        'student__user', 'student__department', 'semester__academic_session'
    ).order_by('student__roll_number', 'semester__start_date')
    history = _filtered(history, request, [
        'student__roll_number', 'student__registration_number', 'student__user__first_name',
        'student__user__last_name', 'semester__name', 'semester__academic_session__name'
    ])
    rows = []
    for entry in history:
        rows.append({
            'cells': [entry.student.roll_number, entry.student.user.get_full_name() or entry.student.user.username, entry.student.department.code, f'{entry.semester.academic_session.name} — {entry.semester.name}', entry.get_status_display(), entry.enrolled_on, entry.completed_on or '—'],
            'status': entry.get_status_display(),
            'status_class': entry.status.lower(),
            'no_actions': True,
        })
    return _render_list(request, title='Student Semester History', description='Read-only academic progression history. Use the established promotion workflow to change a student’s semester.', columns=['Roll Number', 'Student', 'Department', 'Semester', 'History Status', 'Enrolled On', 'Completed On'], rows=rows, active='history', extra_url='/admin/accounts/studentprofile/', extra_label='Open Student Promotion Tools')


@administrator_required
@require_POST
def toggle_user_status(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    if user.pk == request.user.pk or user.is_superuser or user.role == User.Role.ADMINISTRATOR:
        messages.error(request, 'This administrator account cannot be deactivated from User Management.')
        return redirect('accounts:user_management:user_accounts')
    user.is_active = not user.is_active
    user.save(update_fields=['is_active'])
    messages.success(request, f'{user.username} account is now {"active" if user.is_active else "deactivated"}. Existing records were preserved.')
    destinations = {
        'user_accounts': 'accounts:user_management:user_accounts',
        'students': 'accounts:user_management:students',
        'teachers': 'accounts:user_management:teachers',
    }
    return redirect(destinations.get(request.GET.get('return_to'), 'accounts:user_management:user_accounts'))


@administrator_required
@require_POST
def toggle_enrollment(request, enrollment_id):
    enrollment = get_object_or_404(StudentEnrollment.objects.select_related('student__user', 'semester_subject'), pk=enrollment_id)
    new_status = not enrollment.is_active
    if new_status:
        try:
            enrollment.full_clean()
        except ValidationError as error:
            messages.error(request, f'Enrollment cannot be reactivated: {error}')
            return redirect('accounts:user_management:enrollments')
    enrollment.is_active = new_status
    enrollment.save(update_fields=['is_active'])
    messages.success(request, 'Enrollment status updated. The record was preserved.')
    return redirect('accounts:user_management:enrollments')


@administrator_required
@require_POST
def toggle_teacher_assignment(request, assignment_id):
    assignment = get_object_or_404(TeacherSubject.objects.select_related('teacher__user', 'teacher__department', 'semester_subject__subject', 'semester_subject__semester'), pk=assignment_id)
    new_status = not assignment.is_active
    if new_status:
        if not assignment.teacher.user.is_active:
            messages.error(request, 'A deactivated teacher cannot receive an active subject assignment.')
            return redirect('accounts:user_management:teacher_assignments')
        if assignment.teacher.department_id != assignment.semester_subject.subject.department_id:
            messages.error(request, 'The teacher and subject must belong to the same department.')
            return redirect('accounts:user_management:teacher_assignments')
        if not assignment.semester_subject.is_active or not assignment.semester_subject.semester.is_active:
            messages.error(request, 'The subject offering and semester must be active before reactivation.')
            return redirect('accounts:user_management:teacher_assignments')
    assignment.is_active = new_status
    assignment.save(update_fields=['is_active'])
    messages.success(request, 'Teacher subject assignment status updated. Existing timetable and attendance history were preserved.')
    return redirect('accounts:user_management:teacher_assignments')

@administrator_required
def user_password_reset(request, user_id):
    user = get_object_or_404(User, pk=user_id)

    # Protect administrator and superuser accounts.
    if user.is_superuser or user.role == User.Role.ADMINISTRATOR:
        messages.error(
            request,
            'Administrator passwords cannot be changed through this interface.'
        )
        return redirect('accounts:user_management:user_accounts')

    if user.role not in [User.Role.STUDENT, User.Role.TEACHER]:
        return HttpResponseForbidden('Invalid account type.')

    if request.method == 'POST':
        form = SetPasswordForm(user, request.POST)

        if form.is_valid():
            form.save()
            messages.success(
                request,
                f'Password for {user.username} was reset successfully.'
            )
            return redirect('accounts:user_management:user_accounts')
    else:
        form = SetPasswordForm(user)

    context = _base_context('Reset User Password', 'accounts')
    context.update({
        'form': form,
        'form_description': (
            f'Set a new password for {user.username}. '
            'The user will need to use the new password when logging in.'
        ),
        'readonly_details': [
            ('Username', user.username),
            ('Full name', user.get_full_name() or '—'),
            ('Role', user.get_role_display()),
        ],
    })

    return render(
        request,
        'accounts/management/form.html',
        context,
    )