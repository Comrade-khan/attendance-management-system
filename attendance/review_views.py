
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import render, redirect

from accounts.models import User
from .models import AttendanceCorrectionRequest
from .services import (
    approve_attendance_correction_request,
    reject_attendance_correction_request,
)


@login_required
def administrator_correction_requests(request):

    # Only administrators and superusers may access this page.
    if not (
        request.user.is_superuser
        or request.user.role == User.Role.ADMINISTRATOR
    ):
        raise PermissionDenied(
            "You are not authorized to review attendance correction requests."
        )

    if request.method == 'POST':

        correction_request_id = request.POST.get('request_id')
        action = request.POST.get('action')
        reviewer_notes = request.POST.get('reviewer_notes', '')

        try:
            if action == 'approve':
                approve_attendance_correction_request(
                    correction_request_id,
                    request.user,
                    reviewer_notes
                )
                messages.success(
                    request,
                    "Attendance correction request approved successfully."
                )

            elif action == 'reject':
                reject_attendance_correction_request(
                    correction_request_id,
                    request.user,
                    reviewer_notes
                )
                messages.success(
                    request,
                    "Attendance correction request rejected successfully."
                )

            else:
                messages.error(
                    request,
                    "Invalid review action."
                )

        except (ValidationError, PermissionDenied) as error:
            messages.error(request, str(error))

        return redirect('attendance:correction_requests')

    correction_requests = (
        AttendanceCorrectionRequest.objects
        .select_related(
            'record__student__user',
            'record__session__timetable__semester_subject__subject',
            'record__session__timetable__semester_subject__semester__academic_session',
            'requested_by__user',
            'reviewed_by',
        )
        .order_by('status', '-created_at')
    )

    context = {
        'correction_requests': correction_requests,
    }

    return render(
        request,
        'attendance/admin_correction_requests.html',
        context
    )


from accounts.management_views import administrator_required, _render_list, _filtered
from .models import AttendanceSession, AttendanceRecord


def _teacher_name(teacher):
    return teacher.user.get_full_name() or teacher.user.username


@administrator_required
def attendance_sessions_list(request):
    sessions = AttendanceSession.objects.select_related('timetable', 'created_by__user')
    sessions = _filtered(sessions, request, [
        'created_by__user__first_name', 'created_by__user__last_name',
        'created_by__user__username',
    ])[:300]
    rows = []
    for s in sessions:
        label = 'Submitted' if s.is_submitted else 'Draft'
        rows.append({
            'cells': [str(s.timetable), s.date, _teacher_name(s.created_by), label, s.submitted_at or '-'],
            'status': label,
            'status_class': label.lower(),
            'no_actions': True,
        })
    return _render_list(
        request, title='Attendance Sessions',
        description='Read-only list of lecture attendance sessions (latest 300).',
        columns=['Lecture', 'Date', 'Teacher', 'Status', 'Submitted At'],
        rows=rows, active='attendance_sessions',
    )


@administrator_required
def attendance_records_list(request):
    records = AttendanceRecord.objects.select_related(
        'session__timetable', 'student__user'
    ).order_by('-session__date', 'student__roll_number')
    records = _filtered(records, request, [
        'student__roll_number', 'student__user__first_name',
        'student__user__last_name', 'status',
    ])[:300]
    rows = []
    for r in records:
        rows.append({
            'cells': [r.student.roll_number, r.student.user.get_full_name() or r.student.user.username,
                      str(r.session.timetable), r.session.date, r.get_status_display(), r.remarks or '-'],
            'status': r.get_status_display(),
            'status_class': r.status.lower(),
            'no_actions': True,
        })
    return _render_list(
        request, title='Attendance Records',
        description='Read-only list of student attendance records (latest 300).',
        columns=['Roll Number', 'Student', 'Lecture', 'Date', 'Status', 'Remarks'],
        rows=rows, active='attendance_records',
    )
