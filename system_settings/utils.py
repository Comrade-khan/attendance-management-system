from .models import SystemSetting


def get_system_settings():
    """
    Return the system settings.
    Create default settings if they do not exist.
    """
    settings, created = SystemSetting.objects.get_or_create(pk=1)
    return settings


def get_attendance_threshold():
    return get_system_settings().attendance_threshold


def get_late_attendance_credit():
    return get_system_settings().late_attendance_credit


def can_teachers_mark_attendance():
    return get_system_settings().teachers_can_mark_attendance


def can_students_export_reports():
    return get_system_settings().students_can_export_reports


def get_offline_sync_expiry_days():
    return get_system_settings().offline_sync_expiry_days