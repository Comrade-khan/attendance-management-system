from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator


class SystemSetting(models.Model):

    # Attendance rules
    attendance_threshold = models.PositiveSmallIntegerField(
        default=70,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(100),
        ],
        help_text="Minimum attendance percentage required."
    )

    late_attendance_credit = models.PositiveSmallIntegerField(
        default=100,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ],
        help_text=(
            "Attendance credit awarded for a late arrival, "
            "from 0 to 100 percent."
        )
    )

    # Teacher permissions
    teachers_can_mark_attendance = models.BooleanField(
        default=True,
        help_text="Allow teachers to mark attendance."
    )

    # Offline attendance synchronization
    offline_sync_expiry_days = models.PositiveSmallIntegerField(
        default=7,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(30),
        ],
        help_text=(
            "Maximum number of days allowed for offline "
            "attendance synchronization."
        )
    )

    # Student report permissions
    students_can_export_reports = models.BooleanField(
        default=False,
        help_text="Allow students to export their own attendance reports."
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "System Setting"
        verbose_name_plural = "System Settings"

    def __str__(self):
        return "System Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)