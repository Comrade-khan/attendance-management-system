from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, Http404

from django.urls import reverse

from system_settings.utils import (
    get_attendance_threshold,
    get_late_attendance_credit,
    can_students_export_reports,
)

from accounts.models import (
    TeacherSubject,
    TeacherProfile,
    StudentProfile,
)

from academics.models import AcademicSession, Semester, Timetable
from attendance.models import AttendanceRecord


def build_student_dashboard_context(request, student_profile):
    # Get system settings.
    attendance_threshold = get_attendance_threshold()
    late_attendance_credit = get_late_attendance_credit()
    can_export_reports = can_students_export_reports()

    # Fetch only this student's submitted attendance records.
    records = list(
        AttendanceRecord.objects.filter(
            student=student_profile,
            session__is_submitted=True
        ).select_related(
            'session__timetable__semester_subject__subject',
            'session__timetable__semester_subject__semester__academic_session'
        ).order_by(
            '-session__date',
            '-id'
        )
    )

    # Build semester filter options.
    semesters = {}
    for record in records:
        semester = record.session.timetable.semester_subject.semester
        academic_session = semester.academic_session
        semesters[semester.id] = {
            'id': semester.id,
            'label': f'{academic_session.name} - {semester.name}',
        }

    semester_options = sorted(
        semesters.values(),
        key=lambda item: item['label']
    )

    # Get selected semester.
    try:
        selected_semester_id = int(request.GET.get('semester', 0))
    except (TypeError, ValueError):
        selected_semester_id = 0

    if selected_semester_id not in semesters:
        selected_semester_id = 0

    # Build subject options based on selected semester.
    subjects = {}
    for record in records:
        semester_subject = record.session.timetable.semester_subject
        if selected_semester_id and semester_subject.semester_id != selected_semester_id:
            continue
        subject = semester_subject.subject
        subjects[subject.id] = {
            'id': subject.id,
            'label': f'{subject.name} ({subject.code})',
        }

    subject_options = sorted(
        subjects.values(),
        key=lambda item: item['label']
    )

    # Get selected subject.
    try:
        selected_subject_id = int(request.GET.get('subject', 0))
    except (TypeError, ValueError):
        selected_subject_id = 0

    if selected_subject_id not in subjects:
        selected_subject_id = 0

    # Apply semester and subject filters.
    filtered_records = []
    for record in records:
        semester_subject = record.session.timetable.semester_subject
        if selected_semester_id and semester_subject.semester_id != selected_semester_id:
            continue
        if selected_subject_id and semester_subject.subject_id != selected_subject_id:
            continue
        filtered_records.append(record)

    # Count each attendance status separately.
    total_lectures = len(filtered_records)
    present_count = sum(
        record.status == AttendanceRecord.Status.PRESENT
        for record in filtered_records
    )
    absent_count = sum(
        record.status == AttendanceRecord.Status.ABSENT
        for record in filtered_records
    )
    late_count = sum(
        record.status == AttendanceRecord.Status.LATE
        for record in filtered_records
    )
    excused_count = sum(
        record.status == AttendanceRecord.Status.EXCUSED
        for record in filtered_records
    )

    # Excused lectures are excluded from the percentage denominator.
    countable_lectures = present_count + late_count + absent_count

    # Calculate earned attendance credits.
    late_credit = late_count * late_attendance_credit / 100
    attendance_credits = round(present_count + late_credit, 2)

    # Calculate overall attendance percentage.
    overall_percentage = (
        round((attendance_credits / countable_lectures) * 100, 1)
        if countable_lectures else 0
    )

    # Check attendance against the configured threshold.
    low_attendance = (
        countable_lectures > 0
        and overall_percentage < attendance_threshold
    )

    # Calculate subject-wise attendance.
    subject_statistics = {}
    for record in filtered_records:
        semester_subject = record.session.timetable.semester_subject
        subject = semester_subject.subject
        semester = semester_subject.semester
        key = semester_subject.id

        if key not in subject_statistics:
            subject_statistics[key] = {
                'subject_name': subject.name,
                'subject_code': subject.code,
                'semester_name': f'{semester.academic_session.name} - {semester.name}',
                'total': 0,
                'countable': 0,
                'present': 0,
                'absent': 0,
                'late': 0,
                'excused': 0,
            }

        stats = subject_statistics[key]
        stats['total'] += 1
        if record.status == AttendanceRecord.Status.PRESENT:
            stats['present'] += 1
            stats['countable'] += 1
        elif record.status == AttendanceRecord.Status.ABSENT:
            stats['absent'] += 1
            stats['countable'] += 1
        elif record.status == AttendanceRecord.Status.LATE:
            stats['late'] += 1
            stats['countable'] += 1
        elif record.status == AttendanceRecord.Status.EXCUSED:
            stats['excused'] += 1

    # Calculate subject-wise percentages.
    subject_stats = []
    for stats in subject_statistics.values():
        subject_late_credit = stats['late'] * late_attendance_credit / 100
        stats['attended'] = round(stats['present'] + subject_late_credit, 2)
        stats['percentage'] = (
            round((stats['attended'] / stats['countable']) * 100, 1)
            if stats['countable'] else 0
        )
        stats['low_attendance'] = (
            stats['countable'] > 0
            and stats['percentage'] < attendance_threshold
        )
        subject_stats.append(stats)

    subject_stats.sort(
        key=lambda item: (item['semester_name'], item['subject_name'])
    )

    return {
        'student_profile': student_profile,
        'semester_options': semester_options,
        'subject_options': subject_options,
        'selected_semester_id': selected_semester_id,
        'selected_subject_id': selected_subject_id,
        'attendance_records': filtered_records,
        'subject_stats': subject_stats,
        'total_lectures': total_lectures,
        'countable_lectures': countable_lectures,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'excused_count': excused_count,
        'attended_count': attendance_credits,
        'late_attendance_credit': late_attendance_credit,
        'overall_percentage': overall_percentage,
        'attendance_threshold': attendance_threshold,
        'low_attendance': low_attendance,
        'can_export_reports': can_export_reports,
    }


# Dedicated administrator module landing pages.
# User Management now opens the custom management interface.
# Other module destinations are intentionally unchanged.
ADMIN_MODULES = {
    'academic': {
        'title': 'Academic Management',
        'description': 'Manage the academic structure of your institution, including sessions, semesters, departments and subjects.',
        'symbol': '▦',
        'items': [
            {'title': 'Academic Sessions', 'description': 'Create and manage academic years and their date ranges.', 'url_name': 'academics:academic_session_list', 'icon': '▦'},
            {'title': 'Semesters', 'description': 'Manage semester names and academic-session relationships.', 'url_name': 'academics:semester_list', 'icon': '▤'},
            {'title': 'Departments', 'description': 'Maintain departments and their active status.', 'url_name': 'academics:department_list', 'icon': '⌂'},
            {'title': 'Subjects', 'description': 'Create subjects, codes and credit-hour details.', 'url_name': 'academics:subject_list', 'icon': '▧'},
            {'title': 'Semester Subjects', 'description': 'Assign subjects to the relevant semesters.', 'url_name': 'academics:semester_subject_list', 'icon': '▥'},
        ],
    },
    'users': {
        'title': 'User Management',
        'description': 'Manage user accounts and the student and teacher profiles connected to the system.',
        'symbol': '♙',
        'items': [
            {'title': 'User Management Overview', 'description': 'View account totals and open all user-management areas.', 'url_name': 'accounts:user_management:home', 'icon': '▦'},
            {'title': 'User Accounts', 'description': 'Review login accounts, roles and account activation.', 'url_name': 'accounts:user_management:user_accounts', 'icon': '♙'},
            {'title': 'Student Profiles', 'description': 'Manage student identity and academic profile details.', 'url_name': 'accounts:user_management:students', 'icon': '♧'},
            {'title': 'Teacher Profiles', 'description': 'Manage teacher details and attendance permissions.', 'url_name': 'accounts:user_management:teachers', 'icon': '♙'},
            {'title': 'Student Enrollments', 'description': 'Manage student subject enrollments.', 'url_name': 'accounts:user_management:enrollments', 'icon': '✓'},
            {'title': 'Teacher Subject Assignments', 'description': 'Manage which subject offerings are assigned to teachers.', 'url_name': 'accounts:user_management:teacher_assignments', 'icon': '▥'},
            {'title': 'Student Semester History', 'description': 'Review current and completed semester history (read-only).', 'url_name': 'accounts:user_management:semester_history', 'icon': '◷'},
        ],
    },
    'attendance': {
        'title': 'Attendance Management',
        'description': 'Review lecture-wise attendance, submitted attendance sessions and correction requests.',
        'symbol': '✓',
        'items': [
            {'title': 'Attendance Sessions', 'description': 'Review lecture sessions created from the approved timetable.', 'url': '/admin/attendance/attendancesession/', 'icon': '▤'},
            {'title': 'Attendance Records', 'description': 'Review student attendance status recorded for each lecture.', 'url': '/admin/attendance/attendancerecord/', 'icon': '✓'},
            {'title': 'Correction Requests', 'description': 'Approve or reject teacher requests to correct finalized attendance.', 'url_name': 'attendance:correction_requests', 'icon': '↻'},
        ],
    },
    'timetable': {
        'title': 'Timetable Management',
        'description': 'Maintain scheduled classes, assigned teachers, classroom details and recurring lecture times.',
        'symbol': '▤',
        'items': [
            {'title': 'Timetable Entries', 'description': 'Create and manage the scheduled class timetable.', 'url': '/academic-management/timetable/', 'icon': '▤'},
        ],
    },
}


@login_required
def admin_module_page(request, module_slug):
    """Render a dedicated landing page for an administrator management module."""
    if not (request.user.is_superuser or request.user.role == 'ADMINISTRATOR'):
        return HttpResponseForbidden('You are not authorized to access administrator modules.')

    module = ADMIN_MODULES.get(module_slug)
    if module is None:
        raise Http404('Management module not found.')

    module_items = []
    for item in module['items']:
        action = item.copy()
        if action.get('url_name'):
            action['url'] = reverse(action.pop('url_name'))
        module_items.append(action)

    return render(
        request,
        'dashboard/module_home.html',
        {'module': module, 'module_items': module_items, 'active_module': module_slug}
    )


@login_required
def dashboard_home(request):
    user_role = request.user.role

    if user_role == 'ADMINISTRATOR':
        context = {
            'academic_session_count': AcademicSession.objects.count(),
            'semester_count': Semester.objects.count(),
            'student_count': StudentProfile.objects.count(),
            'teacher_count': TeacherProfile.objects.count(),
        }
        return render(request, 'dashboard/dashboard_home.html', context)

    if user_role == 'TEACHER':
        try:
            teacher_profile = request.user.teacher_profile
        except TeacherProfile.DoesNotExist:
            return HttpResponseForbidden('Teacher profile not found.')

        assigned_subjects = (
            TeacherSubject.objects.filter(teacher=teacher_profile, is_active=True)
            .select_related('semester_subject__subject', 'semester_subject__semester__academic_session')
        )
        timetable_entries = (
            Timetable.objects.filter(teacher=teacher_profile, is_active=True)
            .select_related('semester_subject__subject', 'semester_subject__semester__academic_session')
            .order_by('day', 'start_time')
        )
        context = {
            'assigned_subjects': assigned_subjects,
            'timetable_entries': timetable_entries,
            'subject_count': assigned_subjects.count(),
            'class_count': timetable_entries.count(),
        }
        return render(request, 'dashboard/teacher_dashboard.html', context)

    if user_role == 'STUDENT':
        try:
            student_profile = request.user.student_profile
        except StudentProfile.DoesNotExist:
            return HttpResponseForbidden('Student profile not found.')
        context = build_student_dashboard_context(request, student_profile)
        return render(request, 'dashboard/student_dashboard.html', context)

    return HttpResponseForbidden('Your account does not have a valid dashboard role.')
