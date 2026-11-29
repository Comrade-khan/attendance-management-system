
from django.urls import path

from . import views
from . import review_views

app_name = 'attendance'

urlpatterns = [
    path(
        'lecture/<int:timetable_id>/',
        views.mark_attendance,
        name='mark_attendance'
    ),

    path(
        'session/<int:session_id>/correction-request/',
        views.request_attendance_correction,
        name='request_correction'
    ),

   path(
        'sync/',
        views.sync_offline_attendance,
        name='sync_offline_attendance'
    ),
    path(
        'correction-requests/',
        review_views.administrator_correction_requests,
        name='correction_requests'
    ),
    path('sessions/', review_views.attendance_sessions_list, name='attendance_sessions'),
    path('records/', review_views.attendance_records_list, name='attendance_records'),
]
