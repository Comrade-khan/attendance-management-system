
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from academics.models import Semester

from .models import (
    StudentProfile,
    StudentSemesterHistory,
    StudentEnrollment,
)


@transaction.atomic
def promote_student(student_id, destination_semester_id):
    student = (
        StudentProfile.objects
        .select_for_update()
        .select_related('semester', 'department')
        .get(pk=student_id)
    )

    destination_semester = (
    Semester.objects
    .select_related('academic_session')
    .get(pk=destination_semester_id)
    )

    if not destination_semester.is_active:
        raise ValidationError(
            "The destination semester is inactive."
        )

    if (
        destination_semester.academic_session.department_id
        != student.department_id
    ):
        raise ValidationError(
            "The destination semester must belong to "
            "the student's department."
        )

    if student.semester_id == destination_semester.id:
        raise ValidationError(
            "The student is already assigned to this semester."
        )

    if StudentSemesterHistory.objects.filter(
        student=student,
        semester=destination_semester
    ).exists():
        raise ValidationError(
            "The student already has a history record "
            "for this semester."
        )

    current_history = (
        StudentSemesterHistory.objects
        .select_for_update()
        .filter(
            student=student,
            status=StudentSemesterHistory.Status.CURRENT
        )
        .first()
    )

    if not current_history:
        raise ValidationError(
            "No current semester history was found for this student."
        )

    if current_history.semester_id != student.semester_id:
        raise ValidationError(
            "The student's current semester and history do not match."
        )

    today = timezone.localdate()

    current_history.status = StudentSemesterHistory.Status.COMPLETED
    current_history.completed_on = today
    current_history.save(
        update_fields=['status', 'completed_on']
    )

    StudentSemesterHistory.objects.create(
        student=student,
        semester=destination_semester,
        enrolled_on=destination_semester.start_date,
        status=StudentSemesterHistory.Status.CURRENT,
    )

    StudentEnrollment.objects.filter(
        student=student,
        semester_subject__semester_id=student.semester_id,
        is_active=True
    ).update(is_active=False)

    student.semester = destination_semester
    student.save(update_fields=['semester'])

    return student
