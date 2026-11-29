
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
