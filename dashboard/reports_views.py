from datetime import date

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from accounts.models import User, StudentProfile
from academics.models import AcademicSession, Semester, Subject
from attendance.models import AttendanceRecord
from system_settings.utils import (
    get_attendance_threshold,
    get_late_attendance_credit,
)


def get_integer_filter(request, parameter_name):
    try:
        value = int(request.GET.get(parameter_name, 0))
        return value if value > 0 else 0
    except (TypeError, ValueError):
        return 0


def calculate_attendance_stats(stats, late_credit):
    """
    Calculate attendance credits and percentage.

    Present = 100% credit
    Late = configurable credit
    Absent = 0% credit
    Excused = excluded from percentage calculation
    """

    countable = (
        stats['present']
        + stats['late']
        + stats['absent']
    )

    attendance_credits = (
        stats['present']
        + (stats['late'] * late_credit / 100)
    )

    stats['countable'] = countable
    stats['attended'] = round(attendance_credits, 2)
    stats['attendance_credits'] = round(attendance_credits, 2)

    stats['percentage'] = (
        round((attendance_credits / countable) * 100, 1)
        if countable
        else 0
    )

    return stats


@login_required
def attendance_reports(request):

    # Only administrators and superusers can access reports.
    if not (
        request.user.is_superuser
        or request.user.role == User.Role.ADMINISTRATOR
    ):
        raise PermissionDenied(
            "You are not authorized to access attendance reports."
        )

    # Read configurable attendance settings.
    attendance_threshold = get_attendance_threshold()
    late_attendance_credit = get_late_attendance_credit()

    # Fetch submitted attendance records only.
    records = (
        AttendanceRecord.objects
        .filter(session__is_submitted=True)
        .select_related(
            'student__user',
            'session__timetable__semester_subject__subject',
            'session__timetable__semester_subject__semester__academic_session',
        )
        .order_by(
            '-session__date',
            'student__roll_number'
        )
    )

    # Dropdown options.
    academic_sessions = AcademicSession.objects.filter(
        semesters__semester_subjects__timetable_entries__attendance_sessions__is_submitted=True
    ).distinct().order_by('-start_date')

    semesters = Semester.objects.filter(
        semester_subjects__timetable_entries__attendance_sessions__is_submitted=True
    ).select_related(
        'academic_session'
    ).distinct().order_by(
        'academic_session__start_date',
        'start_date'
    )

    subjects = Subject.objects.filter(
        semester_offerings__timetable_entries__attendance_sessions__is_submitted=True
    ).distinct().order_by('name')

    students = StudentProfile.objects.filter(
        attendance_records__session__is_submitted=True
    ).select_related(
        'user'
    ).distinct().order_by(
        'roll_number'
    )

    # Read selected filters.
    selected_session_id = get_integer_filter(
        request, 'academic_session'
    )

    selected_semester_id = get_integer_filter(
        request, 'semester'
    )

    selected_subject_id = get_integer_filter(
        request, 'subject'
    )

    selected_student_id = get_integer_filter(
        request, 'student'
    )

    start_date_value = request.GET.get('start_date', '').strip()
    end_date_value = request.GET.get('end_date', '').strip()

    errors = []
    start_date = None
    end_date = None

    # Validate dates.
    if start_date_value:
        try:
            start_date = date.fromisoformat(start_date_value)
        except ValueError:
            errors.append('Please enter a valid start date.')

    if end_date_value:
        try:
            end_date = date.fromisoformat(end_date_value)
        except ValueError:
            errors.append('Please enter a valid end date.')

    if start_date and end_date and start_date > end_date:
        errors.append('Start date cannot be later than end date.')

    # Academic session filter.
    if selected_session_id:
        if academic_sessions.filter(id=selected_session_id).exists():
            records = records.filter(
                session__timetable__semester_subject__semester__academic_session_id=selected_session_id
            )
        else:
            selected_session_id = 0

    # Semester filter.
    if selected_semester_id:
        if semesters.filter(id=selected_semester_id).exists():
            records = records.filter(
                session__timetable__semester_subject__semester_id=selected_semester_id
            )
        else:
            selected_semester_id = 0

    # Subject filter.
    if selected_subject_id:
        if subjects.filter(id=selected_subject_id).exists():
            records = records.filter(
                session__timetable__semester_subject__subject_id=selected_subject_id
            )
        else:
            selected_subject_id = 0

    # Student filter.
    if selected_student_id:
        if students.filter(id=selected_student_id).exists():
            records = records.filter(
                student_id=selected_student_id
            )
        else:
            selected_student_id = 0

    # Date filters.
    if not errors:
        if start_date:
            records = records.filter(
                session__date__gte=start_date
            )

        if end_date:
            records = records.filter(
                session__date__lte=end_date
            )

    records = list(records)

    # Overall attendance statistics.
    total_records = len(records)

    present_count = sum(
        record.status == AttendanceRecord.Status.PRESENT
        for record in records
    )

    absent_count = sum(
        record.status == AttendanceRecord.Status.ABSENT
        for record in records
    )

    late_count = sum(
        record.status == AttendanceRecord.Status.LATE
        for record in records
    )

    excused_count = sum(
        record.status == AttendanceRecord.Status.EXCUSED
        for record in records
    )

    overall_stats = calculate_attendance_stats(
        {
            'present': present_count,
            'late': late_count,
            'absent': absent_count,
            'excused': excused_count,
        },
        late_attendance_credit
    )

    countable_records = overall_stats['countable']
    attendance_credits = overall_stats['attendance_credits']
    attendance_percentage = overall_stats['percentage']

    # Overall low-attendance indicator.
    low_attendance = (
        countable_records > 0
        and attendance_percentage < attendance_threshold
    )

    # Student-wise and subject-wise statistics.
    student_statistics = {}
    subject_statistics = {}

    for record in records:

        student = record.student

        semester_subject = (
            record.session.timetable.semester_subject
        )

        subject = semester_subject.subject
        semester = semester_subject.semester

        # Student grouping.
        if student.id not in student_statistics:
            student_statistics[student.id] = {
                'student_name': (
                    student.user.get_full_name()
                    or student.user.username
                ),
                'roll_number': student.roll_number,
                'total': 0,
                'present': 0,
                'absent': 0,
                'late': 0,
                'excused': 0,
            }

        student_stats = student_statistics[student.id]
        student_stats['total'] += 1

        # Subject grouping.
        if semester_subject.id not in subject_statistics:
            subject_statistics[semester_subject.id] = {
                'subject_name': subject.name,
                'subject_code': subject.code,
                'semester_name': (
                    f'{semester.academic_session.name} - {semester.name}'
                ),
                'total': 0,
                'present': 0,
                'absent': 0,
                'late': 0,
                'excused': 0,
            }

        subject_stats = subject_statistics[semester_subject.id]
        subject_stats['total'] += 1

        # Update status counts.
        if record.status == AttendanceRecord.Status.PRESENT:
            student_stats['present'] += 1
            subject_stats['present'] += 1

        elif record.status == AttendanceRecord.Status.ABSENT:
            student_stats['absent'] += 1
            subject_stats['absent'] += 1

        elif record.status == AttendanceRecord.Status.LATE:
            student_stats['late'] += 1
            subject_stats['late'] += 1

        elif record.status == AttendanceRecord.Status.EXCUSED:
            student_stats['excused'] += 1
            subject_stats['excused'] += 1

    # Calculate student-wise percentages.
    student_report = []

    for stats in student_statistics.values():

        calculate_attendance_stats(
            stats,
            late_attendance_credit
        )

        stats['low_attendance'] = (
            stats['countable'] > 0
            and stats['percentage'] < attendance_threshold
        )

        student_report.append(stats)

    student_report.sort(
        key=lambda item: item['roll_number']
    )

    # Calculate subject-wise percentages.
    subject_report = []

    for stats in subject_statistics.values():

        calculate_attendance_stats(
            stats,
            late_attendance_credit
        )

        stats['low_attendance'] = (
            stats['countable'] > 0
            and stats['percentage'] < attendance_threshold
        )

        subject_report.append(stats)

    subject_report.sort(
        key=lambda item: (
            item['semester_name'],
            item['subject_name']
        )
    )

    context = {
        'academic_sessions': academic_sessions,
        'semesters': semesters,
        'subjects': subjects,
        'students': students,

        'selected_session_id': selected_session_id,
        'selected_semester_id': selected_semester_id,
        'selected_subject_id': selected_subject_id,
        'selected_student_id': selected_student_id,

        'start_date_value': start_date_value,
        'end_date_value': end_date_value,
        'errors': errors,

        'total_records': total_records,
        'countable_records': countable_records,

        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'excused_count': excused_count,

        'attended_count': attendance_credits,
        'attendance_credits': attendance_credits,
        'attendance_percentage': attendance_percentage,

        'attendance_threshold': attendance_threshold,
        'late_attendance_credit': late_attendance_credit,
        'low_attendance': low_attendance,

        'student_report': student_report,
        'subject_report': subject_report,
    }

    return render(
        request,
        'dashboard/attendance_reports.html',
        context
    )