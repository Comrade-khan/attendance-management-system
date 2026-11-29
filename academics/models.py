
from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.code})"


class AcademicSession(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='academic_sessions'
    )

    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date']
        constraints = [
            models.UniqueConstraint(
                fields=['department', 'name'],
                name='unique_session_per_department'
            )
        ]

    def __str__(self):
        return f"{self.department.code} - {self.name}"


class Semester(models.Model):
    academic_session = models.ForeignKey(
        AcademicSession,
        on_delete=models.PROTECT,
        related_name='semesters'
    )

    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['start_date']
        constraints = [
            models.UniqueConstraint(
                fields=['academic_session', 'name'],
                name='unique_semester_per_session'
            )
        ]

    def __str__(self):
        return f"{self.academic_session.name} - {self.name}"


class Subject(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='subjects'
    )

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30)
    credit_hours = models.PositiveSmallIntegerField(default=3)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['department', 'code'],
                name='unique_subject_code_per_department'
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class SemesterSubject(models.Model):
    semester = models.ForeignKey(
        Semester,
        on_delete=models.PROTECT,
        related_name='semester_subjects'
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='semester_offerings'
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['subject__name']
        constraints = [
            models.UniqueConstraint(
                fields=['semester', 'subject'],
                name='unique_subject_per_semester'
            )
        ]

    def __str__(self):
        return f"{self.semester} - {self.subject.name}"

from django.core.exceptions import ValidationError


class Timetable(models.Model):

    class WeekDay(models.TextChoices):
        MONDAY = 'MONDAY', 'Monday'
        TUESDAY = 'TUESDAY', 'Tuesday'
        WEDNESDAY = 'WEDNESDAY', 'Wednesday'
        THURSDAY = 'THURSDAY', 'Thursday'
        FRIDAY = 'FRIDAY', 'Friday'
        SATURDAY = 'SATURDAY', 'Saturday'
        SUNDAY = 'SUNDAY', 'Sunday'

    semester_subject = models.ForeignKey(
        SemesterSubject,
        on_delete=models.PROTECT,
        related_name='timetable_entries'
    )

    teacher = models.ForeignKey(
        'accounts.TeacherProfile',
        on_delete=models.PROTECT,
        related_name='timetable_entries'
    )

    day = models.CharField(
        max_length=10,
        choices=WeekDay.choices
    )

    start_time = models.TimeField()
    end_time = models.TimeField()

    classroom = models.CharField(
        max_length=50,
        blank=True
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['day', 'start_time']

    def clean(self):
        super().clean()

        if not self.semester_subject_id or not self.teacher_id:
            return

        from django.apps import apps

        TeacherSubject = apps.get_model(
            'accounts',
            'TeacherSubject'
        )

        if self.start_time and self.end_time:
            if self.start_time >= self.end_time:
                raise ValidationError({
                    'end_time': 'End time must be later than start time.'
                })

        if not TeacherSubject.objects.filter(
            teacher_id=self.teacher_id,
            semester_subject_id=self.semester_subject_id,
            is_active=True
        ).exists():
            raise ValidationError(
                'This teacher is not actively assigned to this subject.'
            )

        if (
            self.teacher.department_id
            != self.semester_subject.subject.department_id
        ):
            raise ValidationError(
                'The teacher and subject must belong to the same department.'
            )

        if not self.day or not self.start_time or not self.end_time:
            return

        overlapping_entries = Timetable.objects.filter(
            day=self.day,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
            is_active=True
        ).exclude(pk=self.pk)

        # A teacher cannot have two overlapping classes.
        if overlapping_entries.filter(
            teacher_id=self.teacher_id
        ).exists():
            raise ValidationError(
                'This teacher already has another class at this time.'
            )

        # A semester cannot have two overlapping classes.
        if overlapping_entries.filter(
            semester_subject__semester_id=(
                self.semester_subject.semester_id
            )
        ).exists():
            raise ValidationError(
                'This semester already has another class at this time.'
            )

    def __str__(self):
        return (
            f"{self.semester_subject.subject.name} - "
            f"{self.get_day_display()} - "
            f"{self.start_time} to {self.end_time}"
        )
