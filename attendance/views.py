
from datetime import date
import hashlib
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseForbidden
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from accounts.models import User, TeacherProfile
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from django.db import IntegrityError
from system_settings.utils import can_teachers_mark_attendance
import json
from uuid import UUID

from django.db import transaction
from django.core import signing
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from system_settings.utils import get_offline_sync_expiry_days

from .models import (
    AttendanceSession,
    AttendanceRecord,
    AttendanceCorrectionRequest,
)

from .services import (
    create_attendance_correction_request,
)
from .models import AttendanceSession, AttendanceRecord

from .services import (
    get_teacher_timetable,
    get_eligible_students,
    get_attendance_session,
    get_or_create_attendance_session,
    save_attendance_records,
    get_teacher_timetable,
    create_attendance_correction_request,
)



def render_attendance_page(
    request,
    timetable,
    students,
    attendance_date,
    session=None,
    error_message="",
    submitted_statuses=None
):
    record_map = {}

    if session:
        record_map = {
            record.student_id: record
            for record in (
                AttendanceRecord.objects
                .filter(session=session)
                .select_related('student__user')
            )
        }

    status_labels = dict(
        AttendanceRecord.Status.choices
    )

    student_rows = []

    for student in students:
        record = record_map.get(student.pk)

        if submitted_statuses is not None:
            selected_status = submitted_statuses.get(
                student.pk,
                ""
            )
        elif record:
            selected_status = record.status
        else:
            selected_status = ""

        student_rows.append({
            'student': student,
            'selected_status': selected_status,
            'status_label': status_labels.get(
                selected_status,
                'Not marked'
            )
        })

    offline_sync_token = ""

    if session and not session.is_submitted:
        offline_sync_token = signing.dumps(
            {
                'session_id': session.pk,
                'teacher_id': session.created_by_id,
                'timetable_id': timetable.pk,
            },
            salt='attendance.offline.sync'
        )

    context = {
        'timetable': timetable,
        'students': students,
        'student_rows': student_rows,
        'attendance_date': attendance_date.isoformat(),
        'attendance_session': session,
        'status_choices': AttendanceRecord.Status.choices,
        'error_message': error_message,
        'offline_sync_token': offline_sync_token,
    }

    return render(
        request,
        'attendance/mark_attendance.html',
        context
    )



@login_required
def mark_attendance(request, timetable_id):

    if request.user.role != User.Role.TEACHER:
        return HttpResponseForbidden(
            "Only teachers can access this page."
        )

    # Check the global teacher attendance permission.
    if not can_teachers_mark_attendance():
        return HttpResponseForbidden(
            "Attendance marking is currently disabled by the administrator."
        )

    try:
        teacher_profile = request.user.teacher_profile

    except TeacherProfile.DoesNotExist:
        return HttpResponseForbidden(
            "Teacher profile not found."
        )

    try:
        timetable = get_teacher_timetable(
            teacher_profile,
            timetable_id
        )

    except PermissionDenied as error:
        return HttpResponseForbidden(str(error))

    students = list(
        get_eligible_students(timetable)
    )

    # GET REQUEST
    if request.method == 'GET':

        raw_date = request.GET.get('date', '')

        if raw_date:
            try:
                attendance_date = date.fromisoformat(raw_date)

            except ValueError:
                attendance_date = timezone.localdate()

                return render_attendance_page(
                    request,
                    timetable,
                    students,
                    attendance_date,
                    error_message="Please select a valid lecture date."
                )
        else:
            attendance_date = timezone.localdate()

        expected_day = timetable.day
        actual_day = attendance_date.strftime('%A').upper()

        if actual_day != expected_day:
            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                error_message=(
                    f"This timetable is scheduled for {timetable.get_day_display()}. "
                    "Please select a matching date."
                )
            )

        try:
            session = get_attendance_session(
                teacher_profile,
                timetable,
                attendance_date
            )

        except PermissionDenied as error:
            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                error_message=str(error)
            )

        return render_attendance_page(
            request,
            timetable,
            students,
            attendance_date,
            session=session
        )

    # POST REQUEST
    raw_date = request.POST.get('attendance_date', '')

    try:
        attendance_date = date.fromisoformat(raw_date)

    except ValueError:
        return render_attendance_page(
            request,
            timetable,
            students,
            timezone.localdate(),
            error_message="Please select a valid lecture date."
        )

    expected_day = timetable.day
    actual_day = attendance_date.strftime('%A').upper()

    if actual_day != expected_day:
        return render_attendance_page(
            request,
            timetable,
            students,
            attendance_date,
            error_message=(
                f"This timetable is scheduled for {timetable.get_day_display()}. "
                "Please select a matching date."
            )
        )

    action = request.POST.get('action')

    # STEP 1: OPEN OR CREATE ATTENDANCE SESSION
    if action == 'open_session':

        try:
            session, created = get_or_create_attendance_session(
                teacher_profile,
                timetable,
                attendance_date
            )

            if created:
                messages.success(
                    request,
                    "Attendance session created successfully."
                )
            else:
                messages.success(
                    request,
                    "Existing attendance session opened successfully."
                )

            url = reverse(
                'attendance:mark_attendance',
                args=[timetable.pk]
            )

            return redirect(
                f"{url}?date={attendance_date.isoformat()}"
            )

        except PermissionDenied as error:
            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                error_message=str(error)
            )

        except ValidationError as error:
            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                error_message=" ".join(error.messages)
            )

    # STEP 2: SAVE DRAFT OR SUBMIT ATTENDANCE
    if action in ['save_draft', 'submit_attendance']:

        raw_session_id = request.POST.get('session_id', '')

        try:
            session_id = int(raw_session_id)

        except (ValueError, TypeError):
            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                error_message="Invalid attendance session."
            )

        expected_fields = {
            f"status_{student.pk}"
            for student in students
        }

        provided_fields = {
            key
            for key in request.POST.keys()
            if key.startswith('status_')
        }

        if not provided_fields.issubset(expected_fields):
            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                error_message="Invalid student information was submitted."
            )

        statuses_by_student_id = {}

        for student in students:
            raw_status = request.POST.get(
                f"status_{student.pk}",
                ""
            )

            statuses_by_student_id[student.pk] = raw_status

        is_final_submission = (
            action == 'submit_attendance'
        )

        try:
            session, saved_count = save_attendance_records(
                teacher_profile=teacher_profile,
                timetable=timetable,
                session_id=session_id,
                statuses_by_student_id=statuses_by_student_id,
                submit=is_final_submission
            )

            if is_final_submission:
                messages.success(
                    request,
                    f"Attendance submitted and locked successfully for {saved_count} students."
                )
            else:
                messages.success(
                    request,
                    f"Attendance draft saved successfully for {saved_count} students."
                )

            url = reverse(
                'attendance:mark_attendance',
                args=[timetable.pk]
            )

            return redirect(
                f"{url}?date={attendance_date.isoformat()}"
            )

        except (PermissionDenied, ValidationError) as error:

            if isinstance(error, ValidationError):
                error_message = " ".join(error.messages)
            else:
                error_message = str(error)

            try:
                session = get_attendance_session(
                    teacher_profile,
                    timetable,
                    attendance_date
                )

            except PermissionDenied:
                session = None

            return render_attendance_page(
                request,
                timetable,
                students,
                attendance_date,
                session=session,
                error_message=error_message,
                submitted_statuses=statuses_by_student_id
            )

    return render_attendance_page(
        request,
        timetable,
        students,
        attendance_date,
        error_message="Invalid attendance action."
    )


@login_required
@require_http_methods(["GET", "POST"])
def request_attendance_correction(request, session_id):

    if request.user.role != User.Role.TEACHER:
        return HttpResponseForbidden(
            "Only teachers can request attendance corrections."
        )

    try:
        teacher_profile = request.user.teacher_profile

    except TeacherProfile.DoesNotExist:
        return HttpResponseForbidden(
            "Teacher profile not found."
        )

    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            'timetable',
            'timetable__semester_subject__subject',
        ),
        pk=session_id,
        created_by=teacher_profile,
        is_submitted=True
    )

    try:

        get_teacher_timetable(
            teacher_profile,
            session.timetable_id
        )

    except PermissionDenied as error:

        return HttpResponseForbidden(str(error))

    records = list(
        AttendanceRecord.objects
        .filter(session=session)
        .select_related(
            'student__user'
        )
        .order_by('student__roll_number')
    )

    pending_record_ids = set(
        AttendanceCorrectionRequest.objects
        .filter(
            record__session=session,
            status=AttendanceCorrectionRequest.Status.PENDING
        )
        .values_list('record_id', flat=True)
    )

    record_rows = [
        {
            'record': record,
            'has_pending': record.pk in pending_record_ids,
        }
        for record in records
    ]

    error_message = ""

    if request.method == 'POST':

        raw_record_id = request.POST.get(
            'record_id',
            ''
        )

        requested_status = request.POST.get(
            'requested_status',
            ''
        )

        reason = request.POST.get(
            'reason',
            ''
        ).strip()

        try:

            record_id = int(raw_record_id)

            correction = create_attendance_correction_request(
                teacher_profile=teacher_profile,
                session_id=session.pk,
                record_id=record_id,
                requested_status=requested_status,
                reason=reason,
            )

            messages.success(
                request,
                f"Correction request #{correction.pk} submitted successfully. "
                "It is now waiting for administrator review."
            )

            from django.urls import reverse

            attendance_url = reverse(
                'attendance:mark_attendance',
                args=[session.timetable_id]
            )

            return redirect(
                f"{attendance_url}?date={session.date.isoformat()}"
            )

        except (ValueError, TypeError):

            error_message = "Please select a valid student."

        except IntegrityError:

            error_message = (
                "A pending correction request already exists "
                "for this student's attendance."
            )

        except (ValidationError, PermissionDenied) as error:

            if isinstance(error, ValidationError):
                error_message = " ".join(error.messages)
            else:
                error_message = str(error)

    context = {
        'session': session,
        'timetable': session.timetable,
        'record_rows': record_rows,
        'status_choices': AttendanceRecord.Status.choices,
        'error_message': error_message,
    }

    return render(
        request,
        'attendance/request_correction.html',
        context
    )

@login_required
@require_POST
def sync_offline_attendance(request):

    if request.user.role != User.Role.TEACHER:
        return JsonResponse(
            {
                'success': False,
                'error': 'Only teachers can synchronize attendance.'
            },
            status=403
        )

    if not can_teachers_mark_attendance():
        return JsonResponse(
            {
                'success': False,
                'error': 'Attendance marking is disabled by the administrator.'
            },
            status=403
        )

    try:
        teacher_profile = request.user.teacher_profile

    except TeacherProfile.DoesNotExist:
        return JsonResponse(
            {
                'success': False,
                'error': 'Teacher profile not found.'
            },
            status=403
        )

    # STEP 1: Read JSON request.
    try:
        payload = json.loads(request.body)

    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {
                'success': False,
                'error': 'Invalid JSON data.'
            },
            status=400
        )

    if not isinstance(payload, dict):
        return JsonResponse(
            {
                'success': False,
                'error': 'Invalid synchronization data.'
            },
            status=400
        )

    token = payload.get('token', '')
    statuses = payload.get('statuses')
    submit = payload.get('submit', False)

    if not isinstance(token, str) or not token:
        return JsonResponse(
            {
                'success': False,
                'error': 'Missing offline synchronization token.'
            },
            status=400
        )

    if not isinstance(statuses, dict) or not statuses:
        return JsonResponse(
            {
                'success': False,
                'error': 'No attendance records were provided.'
            },
            status=400
        )

    if type(submit) is not bool:
        return JsonResponse(
            {
                'success': False,
                'error': 'Invalid submission option.'
            },
            status=400
        )

    # STEP 2: Validate the offline token.
    try:
        token_data = signing.loads(
            token,
            salt='attendance.offline.sync',
            max_age=get_offline_sync_expiry_days() * 24 * 60 * 60
        )

    except signing.SignatureExpired:
        return JsonResponse(
            {
                'success': False,
                'error': 'Offline attendance has expired. Please contact the administrator.'
            },
            status=400
        )

    except signing.BadSignature:
        return JsonResponse(
            {
                'success': False,
                'error': 'Invalid offline synchronization token.'
            },
            status=400
        )

    if (
        not isinstance(token_data, dict)
        or token_data.get('teacher_id') != teacher_profile.pk
        or not isinstance(token_data.get('session_id'), int)
        or not isinstance(token_data.get('timetable_id'), int)
    ):
        return JsonResponse(
            {
                'success': False,
                'error': 'Synchronization authorization failed.'
            },
            status=403
        )

    # STEP 3: Normalize student IDs and attendance statuses.
    normalized_statuses = {}

    try:
        for student_id, status in statuses.items():

            if (
                not isinstance(student_id, str)
                or not student_id.isdigit()
            ):
                raise ValidationError('Invalid student ID.')

            normalized_id = int(student_id)

            if normalized_id in normalized_statuses:
                raise ValidationError(
                    'Duplicate student IDs were provided.'
                )

            if not isinstance(status, str):
                raise ValidationError(
                    'Invalid attendance status.'
                )

            normalized_statuses[normalized_id] = status

    except ValidationError as error:
        return JsonResponse(
            {
                'success': False,
                'error': ' '.join(error.messages)
            },
            status=400
        )

    # STEP 4: Final submissions require a unique submission ID.
    submission_id = None
    submission_hash = None

    if submit:

        raw_submission_id = payload.get('submission_id')

        if not isinstance(raw_submission_id, str):
            return JsonResponse(
                {
                    'success': False,
                    'error': 'Missing final submission ID.'
                },
                status=400
            )

        try:
            submission_id = UUID(raw_submission_id)

        except (ValueError, TypeError, AttributeError):
            return JsonResponse(
                {
                    'success': False,
                    'error': 'Invalid final submission ID.'
                },
                status=400
            )

        # Generate a consistent hash of the attendance data.
        canonical_data = json.dumps(
            normalized_statuses,
            sort_keys=True,
            separators=(',', ':')
        )

        submission_hash = hashlib.sha256(
            canonical_data.encode('utf-8')
        ).hexdigest()

    # STEP 5: Verify teacher authorization and synchronize.
    try:

        timetable = get_teacher_timetable(
            teacher_profile,
            token_data['timetable_id']
        )

        with transaction.atomic():

            session = (
                AttendanceSession.objects
                .select_for_update()
                .filter(
                    pk=token_data['session_id'],
                    timetable=timetable,
                    created_by=teacher_profile
                )
                .first()
            )

            if session is None:
                return JsonResponse(
                    {
                        'success': False,
                        'error': 'Attendance session not found.'
                    },
                    status=404
                )

            # STEP 6: Handle repeated final submissions safely.
            if session.is_submitted:

                if (
                    submit
                    and session.offline_submission_id == submission_id
                    and session.offline_submission_hash == submission_hash
                ):
                    return JsonResponse({
                        'success': True,
                        'message': 'Attendance was already submitted successfully. Duplicate request recognized.',
                        'saved_count': session.records.count(),
                        'submitted': True,
                        'already_processed': True,
                    })

                return JsonResponse(
                    {
                        'success': False,
                        'error': 'This attendance session has already been submitted and locked.'
                    },
                    status=409
                )

            # STEP 7: Save attendance.
            saved_session, saved_count = save_attendance_records(
                teacher_profile=teacher_profile,
                timetable=timetable,
                session_id=session.pk,
                statuses_by_student_id=normalized_statuses,
                submit=submit
            )

            # STEP 8: Store the unique final submission information.
            if submit:

                saved_session.offline_submission_id = submission_id
                saved_session.offline_submission_hash = submission_hash

                saved_session.save(
                    update_fields=[
                        'offline_submission_id',
                        'offline_submission_hash',
                    ]
                )

            return JsonResponse({
                'success': True,
                'message': (
                    'Offline attendance submitted and locked successfully.'
                    if submit
                    else 'Offline attendance draft synchronized successfully.'
                ),
                'saved_count': saved_count,
                'submitted': saved_session.is_submitted,
                'already_processed': False,
            })

    except AttendanceSession.DoesNotExist:
        return JsonResponse(
            {
                'success': False,
                'error': 'Attendance session not found.'
            },
            status=404
        )

    except (PermissionDenied, ValidationError) as error:

        if isinstance(error, ValidationError):
            error_message = ' '.join(error.messages)
        else:
            error_message = str(error)

        return JsonResponse(
            {
                'success': False,
                'error': error_message
            },
            status=400
        )