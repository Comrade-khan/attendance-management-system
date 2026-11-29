
from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.conf import settings
from django.db.models import Q
from accounts.models import StudentProfile, TeacherProfile, StudentEnrollment
from academics.models import Timetable


class AttendanceSession(models.Model):
    timetable = models.ForeignKey(
        Timetable,
        on_delete=models.PROTECT,
        related_name='attendance_sessions'
    )

    date = models.DateField(default=timezone.localdate)

    created_by = models.ForeignKey(
        TeacherProfile,
        on_delete=models.PROTECT,
        related_name='created_attendance_sessions'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    is_submitted = models.BooleanField(default=False)

    submitted_at = models.DateTimeField(
        null=True,
        blank=True
    )
    offline_submission_id = models.UUIDField(
        null=True,
        blank=True,
        unique=True
    )

    offline_submission_hash = models.CharField(
        max_length=64,
        null=True,
        blank=True
    )

    class Meta:
        ordering = ['-date', 'timetable']
        constraints = [
            models.UniqueConstraint(
                fields=['timetable', 'date'],
                name='unique_attendance_session_per_timetable_date'
            )
        ]

    def clean(self):
        super().clean()

        if self.timetable_id and self.date:
            expected_day = self.timetable.day
            actual_day = self.date.strftime('%A').upper()

            if expected_day != actual_day:
                raise ValidationError({
                    'date': (
                        f'This timetable is scheduled for {expected_day}. '
                        f'The selected date is {actual_day}.'
                    )
                })

        if self.timetable_id and self.created_by_id:
            if self.timetable.teacher_id != self.created_by_id:
                raise ValidationError({
                    'created_by': (
                        'Only the teacher assigned to this timetable '
                        'can create its attendance session.'
                    )
                })

    def __str__(self):
        return f'{self.timetable} - {self.date}'


class AttendanceRecord(models.Model):

    class Status(models.TextChoices):
        PRESENT = 'PRESENT', 'Present'
        ABSENT = 'ABSENT', 'Absent'
        LATE = 'LATE', 'Late'
        EXCUSED = 'EXCUSED', 'Excused'

    session = models.ForeignKey(
        AttendanceSession,
        on_delete=models.CASCADE,
        related_name='records'
    )

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.PROTECT,
        related_name='attendance_records'
    )

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PRESENT
    )

    remarks = models.CharField(max_length=255, blank=True)
    marked_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['student__roll_number']
        constraints = [
            models.UniqueConstraint(
                fields=['session', 'student'],
                name='unique_student_attendance_per_session'
            )
        ]

    def clean(self):
        super().clean()

        if self.session_id and self.student_id:

            # Prevent new attendance for deactivated students.
            if not self.student.user.is_active:
                raise ValidationError({
                    'student': (
                        'This student account is deactivated. '
                        'New attendance cannot be marked.'
                    )
                })

            semester_subject = self.session.timetable.semester_subject

            # Check active subject enrollment.
            is_enrolled = StudentEnrollment.objects.filter(
                student=self.student,
                semester_subject=semester_subject,
                is_active=True
            ).exists()

            if not is_enrolled:
                raise ValidationError({
                    'student': (
                        'This student is not actively enrolled '
                        'in the subject for this attendance session.'
                    )
                })

    def __str__(self):
        return f'{self.student} - {self.status}'

class AttendanceCorrectionRequest(models.Model):

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    record = models.ForeignKey(
        AttendanceRecord,
        on_delete=models.PROTECT,
        related_name='correction_requests'
    )

    requested_by = models.ForeignKey(
        TeacherProfile,
        on_delete=models.PROTECT,
        related_name='attendance_correction_requests'
    )

    current_status = models.CharField(
        max_length=10,
        choices=AttendanceRecord.Status.choices
    )

    requested_status = models.CharField(
        max_length=10,
        choices=AttendanceRecord.Status.choices
    )

    reason = models.CharField(
        max_length=500
    )

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='reviewed_attendance_corrections'
    )

    reviewer_notes = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    class Meta:
        ordering = ['-created_at']

        constraints = [
            models.UniqueConstraint(
                fields=['record'],
                condition=Q(status='PENDING'),
                name='unique_pending_attendance_correction'
            )
        ]

    def clean(self):
        super().clean()

        if self.record_id and self.requested_by_id:

            if not self.record.session.is_submitted:
                raise ValidationError(
                    "Correction requests are only allowed "
                    "for submitted attendance."
                )

            if self.record.session.created_by_id != self.requested_by_id:
                raise ValidationError(
                    "Only the teacher who created the attendance "
                    "session can request its correction."
                )

            if self.current_status != self.record.status:
                raise ValidationError(
                    "The attendance status has changed. "
                    "Please refresh before requesting a correction."
                )

            if self.requested_status == self.record.status:
                raise ValidationError(
                    "The requested status is already the current status."
                )

        if not self.reason or not self.reason.strip():
            raise ValidationError({
                'reason': 'Please provide a reason for this correction.'
            })

    def __str__(self):
        return (
            f"Correction #{self.pk} - "
            f"{self.get_status_display()}"
        )
