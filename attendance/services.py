
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import (
    User,
    TeacherSubject,
    StudentProfile,
)

from academics.models import Timetable

from .models import (
    AttendanceSession,
    AttendanceRecord,
    AttendanceCorrectionRequest,
)


def get_teacher_timetable(teacher_profile, timetable_id):

    if not teacher_profile.user.is_active:
        raise PermissionDenied("Your teacher account is inactive.")

    if teacher_profile.user.role != User.Role.TEACHER:
        raise PermissionDenied(
            "Only teacher accounts can access attendance."
        )

    if not teacher_profile.is_attendance_enabled:
        raise PermissionDenied(
            "Attendance marking has been disabled by the administrator."
        )

    timetable = (
        Timetable.objects
        .select_related(
            'teacher__user',
            'semester_subject__subject',
            'semester_subject__semester__academic_session'
        )
        .filter(
            pk=timetable_id,
            teacher=teacher_profile,
            is_active=True,
            semester_subject__is_active=True,
            semester_subject__subject__is_active=True,
            semester_subject__semester__is_active=True,
            semester_subject__semester__academic_session__is_active=True,
        )
        .first()
    )

    if timetable is None:
        raise PermissionDenied(
            "This timetable entry is unavailable or you are not authorized to access it."
        )

    assignment_exists = TeacherSubject.objects.filter(
        teacher=teacher_profile,
        semester_subject=timetable.semester_subject,
        is_active=True
    ).exists()

    if not assignment_exists:
        raise PermissionDenied(
            "You are no longer assigned to this subject."
        )

    return timetable


def get_eligible_students(timetable):

    semester_subject = timetable.semester_subject

    students = (
        StudentProfile.objects
        .filter(
            enrollments__semester_subject=semester_subject,
            enrollments__is_active=True,
            user__is_active=True,
            semester_id=semester_subject.semester_id,
        )
        .select_related(
            'user',
            'department',
            'semester'
        )
        .order_by('roll_number')
        .distinct()
    )

    return students


def get_teacher_attendance_data(teacher_profile, timetable_id):

    timetable = get_teacher_timetable(
        teacher_profile,
        timetable_id
    )

    students = get_eligible_students(timetable)

    return {
        'timetable': timetable,
        'students': students,
    }


def get_attendance_session(
    teacher_profile,
    timetable,
    attendance_date
):
    session = AttendanceSession.objects.filter(
        timetable=timetable,
        date=attendance_date
    ).first()

    if session and session.created_by_id != teacher_profile.pk:
        raise PermissionDenied(
            "This lecture's attendance session was created by another teacher."
        )

    return session


def get_or_create_attendance_session(
    teacher_profile,
    timetable,
    attendance_date
):
    try:

        with transaction.atomic():

            existing_session = (
                AttendanceSession.objects
                .select_for_update()
                .filter(
                    timetable=timetable,
                    date=attendance_date
                )
                .first()
            )

            if existing_session:

                if existing_session.created_by_id != teacher_profile.pk:
                    raise PermissionDenied(
                        "This lecture's attendance session was created by another teacher."
                    )

                return existing_session, False

            session = AttendanceSession(
                timetable=timetable,
                date=attendance_date,
                created_by=teacher_profile
            )

            session.full_clean()
            session.save()

            return session, True

    except IntegrityError:

        existing_session = get_attendance_session(
            teacher_profile,
            timetable,
            attendance_date
        )

        if existing_session:
            return existing_session, False

        raise


def save_attendance_records(
    teacher_profile,
    timetable,
    session_id,
    statuses_by_student_id,
    submit=False
):
    with transaction.atomic():

        session = (
            AttendanceSession.objects
            .select_for_update()
            .filter(
                pk=session_id,
                timetable=timetable,
                created_by=teacher_profile
            )
            .first()
        )

        if session is None:
            raise PermissionDenied(
                "The selected attendance session is unavailable."
            )

        if session.is_submitted:
            raise ValidationError(
                "This attendance session has already been submitted and locked."
            )

        students = list(get_eligible_students(timetable))

        if not students:
            raise ValidationError(
                "There are no eligible students in this subject."
            )

        eligible_ids = {
            student.pk for student in students
        }

        provided_ids = set(statuses_by_student_id.keys())

        if not provided_ids.issubset(eligible_ids):
            raise ValidationError(
                "Invalid student data was included in the attendance form."
            )

        valid_statuses = set(
            AttendanceRecord.Status.values
        )

        for student_id, status in statuses_by_student_id.items():

            if status and status not in valid_statuses:
                raise ValidationError(
                    f"Invalid attendance status for student ID {student_id}."
                )

        if submit:

            missing_students = [
                student_id
                for student_id in eligible_ids
                if not statuses_by_student_id.get(student_id)
            ]

            if missing_students:
                raise ValidationError(
                    "Please select an attendance status for every eligible student before final submission."
                )

        existing_records = {
            record.student_id: record
            for record in (
                AttendanceRecord.objects
                .select_for_update()
                .filter(session=session)
            )
        }

        saved_count = 0

        for student in students:

            status = statuses_by_student_id.get(
                student.pk,
                ""
            )

            existing_record = existing_records.get(
                student.pk
            )

            # Blank means the student is not marked in this draft.
            if not status:

                if existing_record:
                    existing_record.delete()

                continue

            if existing_record:

                record = existing_record
                record.status = status

            else:

                record = AttendanceRecord(
                    session=session,
                    student=student,
                    status=status
                )

            # Explicit validation is important because save()
            # does not automatically call full_clean().
            record.full_clean()
            record.save()

            saved_count += 1

        if saved_count == 0:
            raise ValidationError(
                "Please mark at least one student before saving a draft."
            )

        if submit:

            if saved_count != len(students):
                raise ValidationError(
                    "Every eligible student must have an attendance status."
                )

            session.is_submitted = True
            session.submitted_at = timezone.now()

            session.full_clean()

            session.save(
                update_fields=[
                    'is_submitted',
                    'submitted_at',
                    'updated_at'
                ]
            )

        return session, saved_count

def create_attendance_correction_request(
    teacher_profile,
    session_id,
    record_id,
    requested_status,
    reason
):

    with transaction.atomic():

        session = (
            AttendanceSession.objects
            .select_for_update()
            .filter(
                pk=session_id,
                created_by=teacher_profile,
                is_submitted=True
            )
            .first()
        )

        if session is None:
            raise PermissionDenied(
                "Submitted attendance session not found "
                "or you are not authorized."
            )

        record = (
            AttendanceRecord.objects
            .select_for_update()
            .filter(
                pk=record_id,
                session=session
            )
            .first()
        )

        if record is None:
            raise ValidationError(
                "The selected student attendance record "
                "does not belong to this session."
            )

        correction = AttendanceCorrectionRequest(
            record=record,
            requested_by=teacher_profile,
            current_status=record.status,
            requested_status=requested_status,
            reason=reason.strip(),
        )

        correction.full_clean()
        correction.save()

        return correction



def approve_attendance_correction_request(
    correction_request_id,
    reviewer,
    reviewer_notes=""
):
    if not (
        reviewer.is_superuser
        or reviewer.role == User.Role.ADMINISTRATOR
    ):
        raise PermissionDenied(
            "Only administrators can approve correction requests."
        )

    with transaction.atomic():

        correction = (
            AttendanceCorrectionRequest.objects
            .select_for_update()
            .select_related('record__session')
            .filter(pk=correction_request_id)
            .first()
        )

        if correction is None:
            raise ValidationError(
                "Correction request not found."
            )

        if correction.status != AttendanceCorrectionRequest.Status.PENDING:
            raise ValidationError(
                "This correction request has already been reviewed."
            )

        record = (
            AttendanceRecord.objects
            .select_for_update()
            .get(pk=correction.record_id)
        )

        if not record.session.is_submitted:
            raise ValidationError(
                "The attendance session is no longer submitted."
            )

        if record.status != correction.current_status:
            raise ValidationError(
                "The original attendance status has changed. "
                "This request cannot be approved."
            )

        # Apply the requested attendance status.
        # Preserve the original marked_at timestamp.
        record.status = correction.requested_status
        record.save(update_fields=['status'])

        correction.status = AttendanceCorrectionRequest.Status.APPROVED
        correction.reviewed_by = reviewer
        correction.reviewed_at = timezone.now()
        correction.reviewer_notes = (reviewer_notes or "").strip()

        correction.save(
            update_fields=[
                'status',
                'reviewed_by',
                'reviewed_at',
                'reviewer_notes',
            ]
        )

        return correction


def reject_attendance_correction_request(
    correction_request_id,
    reviewer,
    reviewer_notes=""
):
    if not (
        reviewer.is_superuser
        or reviewer.role == User.Role.ADMINISTRATOR
    ):
        raise PermissionDenied(
            "Only administrators can reject correction requests."
        )

    with transaction.atomic():

        correction = (
            AttendanceCorrectionRequest.objects
            .select_for_update()
            .filter(pk=correction_request_id)
            .first()
        )

        if correction is None:
            raise ValidationError(
                "Correction request not found."
            )

        if correction.status != AttendanceCorrectionRequest.Status.PENDING:
            raise ValidationError(
                "This correction request has already been reviewed."
            )

        correction.status = AttendanceCorrectionRequest.Status.REJECTED
        correction.reviewed_by = reviewer
        correction.reviewed_at = timezone.now()
        correction.reviewer_notes = (reviewer_notes or "").strip()

        correction.save(
            update_fields=[
                'status',
                'reviewed_by',
                'reviewed_at',
                'reviewer_notes',
            ]
        )

        return correction

