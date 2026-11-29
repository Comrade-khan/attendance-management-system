from django.db import models
from django.contrib.auth.models import AbstractUser
from academics.models import Department, Semester, SemesterSubject
from django.core.exceptions import ValidationError
from django.utils import timezone

class User(AbstractUser):

    class Role(models.TextChoices):
        ADMINISTRATOR = 'ADMINISTRATOR', 'Administrator'
        TEACHER = 'TEACHER', 'Teacher'
        STUDENT = 'STUDENT', 'Student'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STUDENT
    )

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"



class StudentProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='student_profile'
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='students'
    )

    semester = models.ForeignKey(
        Semester,
        on_delete=models.PROTECT,
        related_name='students'
    )

    roll_number = models.CharField(max_length=30, unique=True)
    registration_number = models.CharField(
        max_length=50,
        unique=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['roll_number']

    def __str__(self):
        return f"{self.roll_number} - {self.user.get_full_name()}"

class StudentSemesterHistory(models.Model):

    class Status(models.TextChoices):
        CURRENT = 'CURRENT', 'Current'
        COMPLETED = 'COMPLETED', 'Completed'
        WITHDRAWN = 'WITHDRAWN', 'Withdrawn'

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='semester_history'
    )

    semester = models.ForeignKey(
        Semester,
        on_delete=models.PROTECT,
        related_name='student_history'
    )

    enrolled_on = models.DateField(
        default=timezone.localdate
    )

    completed_on = models.DateField(
        null=True,
        blank=True
    )

    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.CURRENT
    )

    class Meta:
        ordering = ['student__roll_number', 'semester__start_date']

        constraints = [
            models.UniqueConstraint(
                fields=['student', 'semester'],
                name='unique_student_semester_history'
            ),
            models.UniqueConstraint(
                fields=['student'],
                condition=models.Q(status='CURRENT'),
                name='unique_current_semester_per_student'
            ),
        ]

    def __str__(self):
        return (
            f"{self.student.roll_number} - "
            f"{self.semester} - "
            f"{self.get_status_display()}"
        )


class TeacherProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='teacher_profile'
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='teachers'
    )

    is_attendance_enabled = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['user__first_name']

    def __str__(self):
        return self.user.get_full_name() or self.user.username



class StudentEnrollment(models.Model):
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='enrollments'
    )

    semester_subject = models.ForeignKey(
        SemesterSubject,
        on_delete=models.PROTECT,
        related_name='student_enrollments'
    )

    is_active = models.BooleanField(default=True)

    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['student__roll_number']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'semester_subject'],
                name='unique_student_subject_enrollment'
            )
        ]

    def clean(self):
        super().clean()

        if self.student_id and not self.student.user.is_active:
            raise ValidationError(
                "Deactivated students cannot be enrolled in subjects."
            )
        if (
            self.student_id
            and self.semester_subject_id
            and self.student.semester_id
                != self.semester_subject.semester_id
        ):
           raise ValidationError(
            "A student can only enroll in subjects "
            "belonging to their assigned semester."
        )

class TeacherSubject(models.Model):
    teacher = models.ForeignKey(
        TeacherProfile,
        on_delete=models.CASCADE,
        related_name='subject_assignments'
    )

    semester_subject = models.ForeignKey(
        SemesterSubject,
        on_delete=models.PROTECT,
        related_name='teacher_assignments'
    )

    is_active = models.BooleanField(default=True)

    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['teacher__user__first_name']
        constraints = [
            models.UniqueConstraint(
                fields=['teacher', 'semester_subject'],
                name='unique_teacher_subject_assignment'
            )
        ]

    def __str__(self):
        return (
            f"{self.teacher} - "
            f"{self.semester_subject.subject.name}"
        )
