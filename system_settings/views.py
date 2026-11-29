from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import render, redirect

from accounts.models import User
from .models import SystemSetting


@login_required
def system_settings_view(request):

    # Only administrators and superusers can access settings.
    if not (
        request.user.is_superuser
        or request.user.role == User.Role.ADMINISTRATOR
    ):
        raise PermissionDenied(
            "You are not authorized to access system settings."
        )

    settings, created = SystemSetting.objects.get_or_create(pk=1)

    if request.method == 'POST':

        try:
            attendance_threshold = int(
                request.POST.get('attendance_threshold', 70)
            )

            late_attendance_credit = int(
                request.POST.get('late_attendance_credit', 100)
            )

            offline_sync_expiry_days = int(
                request.POST.get('offline_sync_expiry_days', 7)
            )

            if not 1 <= attendance_threshold <= 100:
                raise ValueError(
                    "Attendance threshold must be between 1 and 100."
                )

            if not 0 <= late_attendance_credit <= 100:
                raise ValueError(
                    "Late attendance credit must be between 0 and 100."
                )

            if not 1 <= offline_sync_expiry_days <= 30:
                raise ValueError(
                    "Offline sync expiry must be between 1 and 30 days."
                )

            settings.attendance_threshold = attendance_threshold
            settings.late_attendance_credit = late_attendance_credit
            settings.offline_sync_expiry_days = offline_sync_expiry_days

            settings.teachers_can_mark_attendance = (
                request.POST.get('teachers_can_mark_attendance') == 'on'
            )

            settings.students_can_export_reports = (
                request.POST.get('students_can_export_reports') == 'on'
            )

            settings.full_clean()
            settings.save()

            messages.success(
                request,
                "System settings updated successfully."
            )

            return redirect('system_settings:settings')

        except (ValueError, TypeError, ValidationError) as error:
            messages.error(request, str(error))

        except Exception:
            messages.error(
                request,
                "Unable to save settings. Please check your values."
            )

    context = {
        'settings': settings,
    }

    return render(
        request,
        'system_settings/settings.html',
        context
    )